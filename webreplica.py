#!/usr/bin/env python3
"""
WebReplica - Website Cloning Tool
Clones websites with support for 403 handling and optional media file sync
"""

import argparse
import os
import re
import time
import urllib.parse
import urllib.robotparser
from collections import deque
from pathlib import Path
from typing import Set, Dict, Optional
from urllib.parse import urljoin, urlparse, unquote

import requests
from bs4 import BeautifulSoup
from tqdm import tqdm


class WebReplica:
    """Main class for website cloning"""
    
    # Default media file extensions
    DEFAULT_MEDIA_EXTENSIONS = {
        'mp3', 'mp4', 'avi', 'mov', 'wav', 'flac', 'ogg', 'webm', 'm4a',
        'mkv', 'wmv', 'flv', 'aac', 'opus', 'mpeg', 'mpg', '3gp'
    }
    
    # Default User-Agent: Firefox on MacBook
    DEFAULT_USER_AGENT = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:121.0) Gecko/20100101 Firefox/121.0'
    
    # Alternative User-Agent strings to try for 403 errors (only if try_ua_switch is enabled)
    USER_AGENTS = [
        DEFAULT_USER_AGENT,
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    ]
    
    def __init__(
        self,
        base_url: str,
        output_dir: str = './cloned_site',
        include_media: bool = False,
        max_depth: int = 5,
        max_pages: int = 1000,
        user_agent: Optional[str] = None,
        delay: float = 0.5,
        respect_robots: bool = False,
        media_extensions: Optional[Set[str]] = None,
        try_ua_switch: bool = False
    ):
        self.base_url = base_url.rstrip('/')
        self.parsed_base = urlparse(self.base_url)
        self.base_domain = f"{self.parsed_base.scheme}://{self.parsed_base.netloc}"
        
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        
        self.include_media = include_media
        self.max_depth = max_depth
        self.max_pages = max_pages
        self.delay = delay
        self.respect_robots = respect_robots
        
        self.media_extensions = media_extensions or self.DEFAULT_MEDIA_EXTENSIONS
        if media_extensions:
            self.media_extensions = set(media_extensions)
        
        self.try_ua_switch = try_ua_switch
        self.user_agent = user_agent or self.DEFAULT_USER_AGENT
        self.session = requests.Session()
        self.session.headers.update({'User-Agent': self.user_agent})
        
        # Tracking
        self.visited_urls: Set[str] = set()
        self.downloaded_files: Dict[str, str] = {}  # url -> local_path
        self.failed_urls: Set[str] = set()
        self.robots_parser: Optional[urllib.robotparser.RobotFileParser] = None
        
        # Statistics
        self.stats = {
            'pages': 0,
            'media': 0,
            'css': 0,
            'js': 0,
            'images': 0,
            'errors': 0
        }
    
    def _check_robots_txt(self, url: str) -> bool:
        """Check if URL is allowed by robots.txt"""
        if not self.respect_robots:
            return True
        
        if self.robots_parser is None:
            robots_url = urljoin(self.base_url, '/robots.txt')
            try:
                self.robots_parser = urllib.robotparser.RobotFileParser()
                self.robots_parser.set_url(robots_url)
                self.robots_parser.read()
            except Exception:
                # If robots.txt doesn't exist or can't be read, allow all
                return True
        
        return self.robots_parser.can_fetch(self.user_agent, url)
    
    def _is_valid_url(self, url: str) -> bool:
        """Check if URL is a valid HTTP/HTTPS URL"""
        try:
            parsed = urlparse(url)
            # Filter out non-HTTP URLs (tel:, mailto:, javascript:, etc.)
            if parsed.scheme and parsed.scheme not in ('http', 'https', ''):
                return False
            return True
        except Exception:
            return False
    
    def _is_same_domain(self, url: str) -> bool:
        """Check if URL belongs to the same domain"""
        try:
            parsed = urlparse(url)
            return parsed.netloc == self.parsed_base.netloc or parsed.netloc == ''
        except Exception:
            return False
    
    def _is_media_file(self, url: str) -> bool:
        """Check if URL points to a media file"""
        parsed = urlparse(url)
        path = unquote(parsed.path).lower()
        ext = Path(path).suffix.lstrip('.')
        return ext in self.media_extensions
    
    def _extract_css_urls(self, css_content: str, base_url: str) -> Set[str]:
        """Extract all url() references from CSS content"""
        urls = set()
        # Match url() with optional quotes (single, double, or none)
        pattern = r"url\(['\"]?([^'\"\)\s]+)['\"]?\)"
        for match in re.finditer(pattern, css_content):
            url = match.group(1).strip()
            # Skip data URIs and empty URLs
            if url and not url.startswith('data:'):
                absolute_url = urljoin(base_url, url)
                urls.add(absolute_url)
        return urls
    
    def _download_css_assets(self, css_urls: Set[str]):
        """Download all images/fonts referenced in CSS"""
        for url in css_urls:
            if url in self.downloaded_files or url in self.failed_urls:
                continue
            if not self._is_same_domain(url):
                continue
            if not self._check_robots_txt(url):
                continue
            
            print(f"🎨 Downloading CSS asset: {url}")
            content = self._download_file(url)
            if content:
                file_path = self._get_file_path(url)
                self.downloaded_files[url] = str(file_path)
                self._save_file(content, file_path)
                self.stats['images'] += 1
                time.sleep(self.delay * 0.25)  # Shorter delay for assets
    
    def _get_file_path(self, url: str) -> Path:
        """Convert URL to local file path"""
        parsed = urlparse(url)
        path = unquote(parsed.path)
        
        # Remove leading slash
        if path.startswith('/'):
            path = path[1:]
        
        # Handle root URL
        if not path or path == '/':
            path = 'index.html'
        elif not path.endswith(('.html', '.htm', '.php', '.asp', '.aspx', '.jsp')):
            # If no extension, assume it's a directory and add index.html
            if '.' not in os.path.basename(path):
                path = os.path.join(path, 'index.html')
        
        # Ensure HTML files have .html extension
        if path.endswith('/'):
            path = path.rstrip('/') + '/index.html'
        
        return self.output_dir / path
    
    def _download_file(self, url: str, retry_count: int = 3) -> Optional[bytes]:
        """Download a file with retry logic and optional 403 handling"""
        # Reduce retry count if UA switching is disabled
        if not self.try_ua_switch:
            retry_count = 1
        
        for attempt in range(retry_count):
            try:
                # Try different User-Agents if we get 403 and UA switching is enabled
                if self.try_ua_switch and attempt > 0:
                    self.session.headers['User-Agent'] = self.USER_AGENTS[attempt % len(self.USER_AGENTS)]
                
                response = self.session.get(url, timeout=30, allow_redirects=True)
                
                if response.status_code == 200:
                    return response.content
                elif response.status_code == 403:
                    if self.try_ua_switch and attempt < retry_count - 1:
                        print(f"  ⚠️  403 Forbidden for {url}, trying different User-Agent...")
                        time.sleep(self.delay)
                        continue
                    else:
                        # Only print if not trying UA switch (to reduce noise)
                        if not self.try_ua_switch:
                            print(f"  ⚠️  403 Forbidden: {url}")
                        self.failed_urls.add(url)
                        return None
                elif response.status_code == 404:
                    # Don't print 404s to reduce noise
                    self.failed_urls.add(url)
                    return None
                else:
                    if attempt < retry_count - 1:
                        time.sleep(self.delay * 0.5)
                        continue
                    self.failed_urls.add(url)
                    return None
                    
            except requests.exceptions.RequestException as e:
                # Skip non-HTTP URLs silently (tel:, mailto:, etc.)
                if 'No connection adapters' in str(e):
                    self.failed_urls.add(url)
                    return None
                if attempt < retry_count - 1:
                    time.sleep(self.delay * 0.5)
                    continue
                else:
                    # Only print errors for HTTP URLs
                    if url.startswith(('http://', 'https://')):
                        print(f"  ⚠️  Error downloading {url}: {e}")
                    self.failed_urls.add(url)
                    return None
        
        return None
    
    def _save_file(self, content: bytes, file_path: Path):
        """Save content to file, creating directories as needed"""
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(content)
    
    def _rewrite_links(self, html_content: bytes, base_url: str) -> bytes:
        """Rewrite all links in HTML to point to local files"""
        soup = BeautifulSoup(html_content, 'lxml')
        
        # Find all elements with URLs
        for tag in soup.find_all(['a', 'link', 'script', 'img', 'source', 'video', 'audio']):
            url_attr = None
            if tag.name == 'a':
                url_attr = 'href'
            elif tag.name in ['link', 'img', 'source', 'video', 'audio']:
                url_attr = tag.get('href') and 'href' or 'src'
            elif tag.name == 'script':
                url_attr = 'src'
            
            if not url_attr or not tag.get(url_attr):
                continue
            
            original_url = tag[url_attr]
            absolute_url = urljoin(base_url, original_url)
            
            # Only rewrite URLs from the same domain
            if not self._is_same_domain(absolute_url):
                continue
            
            # Check if we've downloaded this file
            if absolute_url in self.downloaded_files:
                # Calculate relative path from current file to target file
                current_path = self._get_file_path(base_url)
                target_path = Path(self.downloaded_files[absolute_url])
                
                try:
                    relative_path = os.path.relpath(target_path, current_path.parent)
                    # Normalize path separators for web
                    relative_path = relative_path.replace('\\', '/')
                    if not relative_path.startswith('.'):
                        relative_path = './' + relative_path
                    tag[url_attr] = relative_path
                except ValueError:
                    # If paths are on different drives (Windows), use absolute path
                    tag[url_attr] = '/' + str(target_path.relative_to(self.output_dir)).replace('\\', '/')
        
        # Also rewrite CSS URLs
        for style in soup.find_all('style'):
            if style.string:
                style.string = self._rewrite_css_urls(style.string, base_url)
        
        return str(soup).encode('utf-8')
    
    def _rewrite_css_urls(self, css_content: str, base_url: str) -> str:
        """Rewrite URLs in CSS content"""
        def replace_url(match):
            url = match.group(1).strip('\'"')
            absolute_url = urljoin(base_url, url)
            
            if self._is_same_domain(absolute_url) and absolute_url in self.downloaded_files:
                target_path = Path(self.downloaded_files[absolute_url])
                current_path = self._get_file_path(base_url)
                try:
                    relative_path = os.path.relpath(target_path, current_path.parent)
                    relative_path = relative_path.replace('\\', '/')
                    if not relative_path.startswith('.'):
                        relative_path = './' + relative_path
                    return f"url('{relative_path}')"
                except ValueError:
                    return match.group(0)
            return match.group(0)
        
        return re.sub(r"url\(['\"]?([^'\"]+)['\"]?\)", replace_url, css_content)
    
    def _process_css_files(self, soup: BeautifulSoup, page_url: str):
        """Download external CSS files and their referenced assets"""
        all_css_urls = set()
        
        # Process external CSS files (<link rel="stylesheet">)
        for link in soup.find_all('link', rel='stylesheet'):
            href = link.get('href')
            if not href:
                continue
            
            css_url = urljoin(page_url, href)
            
            # Skip if already processed or not same domain
            if css_url in self.downloaded_files or not self._is_same_domain(css_url):
                continue
            
            print(f"📋 Downloading CSS: {css_url}")
            css_content = self._download_file(css_url)
            if css_content:
                try:
                    css_text = css_content.decode('utf-8', errors='ignore')
                except Exception:
                    css_text = css_content.decode('latin-1', errors='ignore')
                
                # Extract URLs from CSS and download assets
                css_asset_urls = self._extract_css_urls(css_text, css_url)
                all_css_urls.update(css_asset_urls)
                
                # Save CSS file and track it
                file_path = self._get_file_path(css_url)
                self.downloaded_files[css_url] = str(file_path)
                self._save_file(css_content, file_path)
                self.stats['css'] += 1
        
        # Process inline <style> blocks
        for style in soup.find_all('style'):
            if style.string:
                inline_urls = self._extract_css_urls(style.string, page_url)
                all_css_urls.update(inline_urls)
        
        # Download all CSS-referenced assets
        if all_css_urls:
            print(f"  🖼️  Found {len(all_css_urls)} CSS assets to download")
            self._download_css_assets(all_css_urls)
    
    def _process_page(self, url: str, depth: int) -> Set[str]:
        """Download a page and extract links"""
        if url in self.visited_urls or depth > self.max_depth:
            return set()
        
        if not self._check_robots_txt(url):
            print(f"  🚫 Blocked by robots.txt: {url}")
            return set()
        
        if len(self.visited_urls) >= self.max_pages:
            return set()
        
        self.visited_urls.add(url)
        print(f"📄 [{depth}] Downloading: {url}")
        
        content = self._download_file(url)
        if content is None:
            return set()
        
        file_path = self._get_file_path(url)
        self.downloaded_files[url] = str(file_path)
        
        # Parse HTML to extract and download CSS files + assets FIRST
        try:
            soup = BeautifulSoup(content, 'lxml')
            self._process_css_files(soup, url)
        except Exception as e:
            print(f"  ⚠️  Error processing CSS: {e}")
        
        # Rewrite links before saving (now CSS assets are already downloaded)
        content = self._rewrite_links(content, url)
        self._save_file(content, file_path)
        self.stats['pages'] += 1
        
        # Extract links for further crawling
        links = set()
        try:
            soup = BeautifulSoup(content, 'lxml')
            for tag in soup.find_all('a', href=True):
                link_url = urljoin(url, tag['href'])
                # Filter out invalid URLs and check domain
                if (self._is_valid_url(link_url) and 
                    self._is_same_domain(link_url) and 
                    link_url not in self.visited_urls):
                    # Remove fragments
                    link_url = link_url.split('#')[0]
                    links.add(link_url)
        except Exception as e:
            print(f"  ⚠️  Error parsing HTML: {e}")
        
        time.sleep(self.delay)
        return links
    
    def _process_media_file(self, url: str):
        """Download a media file"""
        if url in self.downloaded_files or url in self.failed_urls:
            return
        
        if not self._is_same_domain(url):
            return
        
        if not self._check_robots_txt(url):
            return
        
        print(f"🎵 Downloading media: {url}")
        content = self._download_file(url)
        if content is None:
            return
        
        file_path = self._get_file_path(url)
        self.downloaded_files[url] = str(file_path)
        self._save_file(content, file_path)
        self.stats['media'] += 1
        time.sleep(self.delay)
    
    def _extract_media_links(self, url: str) -> Set[str]:
        """Extract media file links from a page"""
        media_links = set()
        
        try:
            content = self._download_file(url)
            if content is None:
                return media_links
            
            soup = BeautifulSoup(content, 'lxml')
            
            # Find media links in various tags
            for tag in soup.find_all(['a', 'source', 'video', 'audio', 'img']):
                url_attr = None
                if tag.name == 'a':
                    url_attr = 'href'
                elif tag.name in ['source', 'video', 'audio', 'img']:
                    url_attr = 'src'
                
                if url_attr and tag.get(url_attr):
                    link_url = urljoin(url, tag[url_attr])
                    if self._is_media_file(link_url):
                        media_links.add(link_url)
        except Exception as e:
            print(f"  ⚠️  Error extracting media links: {e}")
        
        return media_links
    
    def clone(self):
        """Main cloning method"""
        print(f"🚀 Starting clone of {self.base_url}")
        print(f"📁 Output directory: {self.output_dir}")
        print(f"🎵 Include media: {self.include_media}")
        print(f"📊 Max depth: {self.max_depth}, Max pages: {self.max_pages}")
        print("-" * 60)
        
        # Queue for BFS crawling
        queue = deque([(self.base_url, 0)])
        all_media_links = set()
        
        # First pass: crawl pages
        with tqdm(desc="Crawling pages", unit="page") as pbar:
            while queue and len(self.visited_urls) < self.max_pages:
                url, depth = queue.popleft()
                
                if url in self.visited_urls:
                    continue
                
                links = self._process_page(url, depth)
                
                # Add new links to queue
                for link in links:
                    if link not in [u for u, _ in queue] and link not in self.visited_urls:
                        queue.append((link, depth + 1))
                
                # Collect media links if enabled
                if self.include_media:
                    media_links = self._extract_media_links(url)
                    all_media_links.update(media_links)
                
                pbar.update(1)
                pbar.set_postfix({
                    'pages': self.stats['pages'],
                    'visited': len(self.visited_urls)
                })
        
        # Second pass: download media files
        if self.include_media and all_media_links:
            print(f"\n🎵 Found {len(all_media_links)} media files to download")
            with tqdm(desc="Downloading media", total=len(all_media_links), unit="file") as pbar:
                for media_url in all_media_links:
                    self._process_media_file(media_url)
                    pbar.update(1)
                    pbar.set_postfix({'downloaded': self.stats['media']})
        
        # Print summary
        print("\n" + "=" * 60)
        print("✅ Cloning complete!")
        print(f"📊 Statistics:")
        print(f"   Pages downloaded: {self.stats['pages']}")
        print(f"   Media files: {self.stats['media']}")
        print(f"   Failed URLs: {len(self.failed_urls)}")
        print(f"   Output directory: {self.output_dir.absolute()}")
        
        if self.failed_urls:
            print(f"\n⚠️  Failed URLs ({len(self.failed_urls)}):")
            for url in list(self.failed_urls)[:10]:  # Show first 10
                print(f"   - {url}")
            if len(self.failed_urls) > 10:
                print(f"   ... and {len(self.failed_urls) - 10} more")


def main():
    parser = argparse.ArgumentParser(
        description='WebReplica - Clone websites with optional media file sync',
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    
    parser.add_argument('url', help='URL of the website to clone')
    parser.add_argument(
        '--output-dir',
        default='./cloned_site',
        help='Output directory (default: ./cloned_site)'
    )
    parser.add_argument(
        '--include-media',
        action='store_true',
        help='Download large media files (MP3, videos, etc.)'
    )
    parser.add_argument(
        '--max-depth',
        type=int,
        default=5,
        help='Maximum crawl depth (default: 5)'
    )
    parser.add_argument(
        '--max-pages',
        type=int,
        default=1000,
        help='Maximum number of pages to download (default: 1000)'
    )
    parser.add_argument(
        '--user-agent',
        help='Custom User-Agent string'
    )
    parser.add_argument(
        '--delay',
        type=float,
        default=0.5,
        help='Delay between requests in seconds (default: 0.5)'
    )
    parser.add_argument(
        '--try-ua-switch',
        action='store_true',
        help='Try different User-Agents on 403 errors (slower, default: False)'
    )
    parser.add_argument(
        '--respect-robots',
        action='store_true',
        help='Respect robots.txt'
    )
    parser.add_argument(
        '--media-extensions',
        help='Comma-separated list of media extensions (default: mp3,mp4,avi,mov,wav,flac,ogg)'
    )
    
    args = parser.parse_args()
    
    media_extensions = None
    if args.media_extensions:
        media_extensions = set(ext.strip() for ext in args.media_extensions.split(','))
    
    replica = WebReplica(
        base_url=args.url,
        output_dir=args.output_dir,
        include_media=args.include_media,
        max_depth=args.max_depth,
        max_pages=args.max_pages,
        user_agent=args.user_agent,
        delay=args.delay,
        respect_robots=args.respect_robots,
        media_extensions=media_extensions,
        try_ua_switch=args.try_ua_switch
    )
    
    try:
        replica.clone()
    except KeyboardInterrupt:
        print("\n\n⚠️  Interrupted by user")
        print(f"📊 Progress: {replica.stats['pages']} pages downloaded")
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()


if __name__ == '__main__':
    main()
