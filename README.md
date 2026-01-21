# WebReplica

A powerful website cloning tool that can create local replicas of websites, with support for handling 403 redirects and optional large media file synchronization.

## Features

- 🌐 Clone entire websites with proper link rewriting
- 🔒 Handle 403 Forbidden errors with configurable headers
- 📁 Optional large media file synchronization (MP3, videos, images, etc.)
- 🔗 Preserve relative and absolute links
- 📝 Respect robots.txt (optional)
- 🎯 Configurable depth and scope limits
- 🚀 Fast parallel downloads

## Installation

1. **Create a virtual environment** (recommended):

```bash
# Create virtual environment
python3 -m venv venv

# Activate virtual environment
# On macOS/Linux:
source venv/bin/activate
# On Windows:
# venv\Scripts\activate
```

2. **Install dependencies**:

```bash
pip install -r requirements.txt
```

## Usage

### Basic Usage

Clone a website to a local directory:

```bash
python webreplica.py https://covenantopc.org
```

### With Media Files

Include large media files (MP3, videos, etc.):

```bash
python webreplica.py https://covenantopc.org --include-media
```

### Handle 403 Errors

Some websites block automated access. By default, WebReplica uses Firefox on MacBook as the User-Agent and skips 403 errors quickly. If you need to try different User-Agents on 403 errors (slower but may work for some sites):

```bash
python webreplica.py https://biblerc.org --include-media --try-ua-switch
```

### Advanced Options

```bash
python webreplica.py <url> [options]

Options:
  --output-dir DIR       Output directory (default: ./cloned_site)
  --include-media        Download large media files (MP3, videos, etc.)
  --max-depth N          Maximum crawl depth (default: 5)
  --max-pages N          Maximum number of pages to download (default: 1000)
  --user-agent STR       Custom User-Agent string (default: Firefox on MacBook)
  --delay SECONDS        Delay between requests (default: 0.5)
  --try-ua-switch        Try different User-Agents on 403 errors (slower, default: False)
  --respect-robots       Respect robots.txt
  --media-extensions     Comma-separated list of media extensions (default: mp3,mp4,avi,mov,wav,flac,ogg)
```

## Examples

```bash
# Clone covenantopc.org with all media files
python webreplica.py https://covenantopc.org --include-media

# Clone biblerc.org with custom settings and UA switching enabled
python webreplica.py https://biblerc.org --include-media --max-depth 3 --delay 0.5 --try-ua-switch

# Clone with custom output directory
python webreplica.py https://covenantopc.org --output-dir ./my_clone --include-media
```

## How It Works

1. **Discovery**: Starts from the given URL and discovers all linked pages
2. **Download**: Downloads HTML, CSS, JavaScript, and optionally media files
3. **Rewriting**: Rewrites all links to point to local files
4. **Error Handling**: Uses Firefox on MacBook User-Agent by default. Optionally tries different User-Agents on 403 errors if `--try-ua-switch` is enabled
5. **Media Filtering**: Optionally skips large media files unless `--include-media` is specified
6. **Speed Optimization**: Fast crawling with minimal delays, filters out non-HTTP URLs (tel:, mailto:, etc.)

## Output Structure

```
cloned_site/
├── index.html
├── css/
├── js/
├── images/
├── media/          # MP3, videos, etc. (if --include-media)
└── ...
```

## Requirements

- Python 3.7+
- See `requirements.txt` for dependencies

## License

MIT License

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.
