# DokuWiki Site Downloader Script
A Python script that allows you to download an entire DokuWiki site (or parts of it) and create a static site from that can be served instead.

## Advantages
- Much faster delivery (with lower server load)
- Reduced attack surface for potential hacks

## Disadvantages
- Need to run the script every time you want to publish changes
- Configuration can be complex and needs good knowledge of web server configuration options
- No interactive tools (web site is static)

## Requirements
- Python3 installed and configured to run on the command line.
- Python modules: 'PyYAML' and 'requests' installed
- Knowledge and understanding of HTML, HTTP, your web server configuration (e.g. `.htaccess`), redirections, etc.

## Should I use this?

From the above it should be clear that this is not suitable for every use-case. Here some thoughts:
- If you want to *archive* a DokuWiki site that you don't want to maintain any longer, but also don't want to delete, this is the right tool for the job.
- If your site has relatively few updates, but experiences a lot of traffic and you want to reduce server load, then this may be a solution for you.
- If your site has many users that regularly want to interact with the site, this is not a good solution for you.
- If your site depends on dynamically generated content (e.g. a comments section), this is not the right solution for you.
- If you don't know how HTML, CSS, JS, etc., nor how to configure your web server and you rely on ready-made solutions for your site, this is not the right approach, as you will need to know all of that.

DISCLAIMER: This script was made with the help of an AI assistant. All code has been thoroughly reviewed (and often rewritten), but the developer takes no responsibility for anything not working as intended, or even causing damage.

That said, it works very reliably for all of my sites :-)

## How does it work?

The script loads a list of URLs, fetches the pages and writes them as HTML files to your disk, maintaining the structure of the original site. You can then upload them (to another place), so that you have a new static site. That is the basic idea.

While downloading, the script also applies a number of search-replace actions, which modify the pages, so that they are more suitable for the new static form. 

## Configuration

All of this is configured in a `config.yaml` file, which you need to set up for each site separately. The precise settings depend on your specific site settings, especially the template used, and other details. There is a sample file provided, but you definitely can not use this "as is" without modifications!

If you want to use the script for multiple sites, you can also override the default name for the config file (`config.yaml`) and use e.g. `mysite1.yaml`, `mysiet2.yaml`, etc. See below for information how to run the script with these files.

### File list

You need to provide the script with a list of pages to load. In the simplest form, this is just a list of URLs that may look as follows:
```
https://www.mysite.com/dokuwiki/start
https://www.mysite.com/dokuwiki/article1
https://www.mysite.com/dokuwiki/article2
https://www.mysite.com/dokuwiki/topic/start
https://www.mysite.com/dokuwiki/topic/article
...
```
For testing, it is recommended to start with a short list of typical articles and only move to a full list once all the replacements (see below) are well configured.

An easy way to create a full list of pages in your DokuWiki installation is the [nspages](https://www.dokuwiki.org/plugin:nspages) plugin. After installation, simply create a new page called `sitemap` in the root namespace of your wiki and add the following code:
```
<nspages -tree -r -exclude:[playground: user:] -h1 -textPages="">
```
The page should then automatically contain a list of all the pages in your wiki (with the exception of the `playground:` and `user:` name spaces). Please see the plugin page for more information on the configuration of this plugin.

It is important that you link to the simplified "XHTML" export of this page, rather than the default page. Assuming your site is under `https://www.mysite.com/dokuwiki/`, and you named this page `sitemap`, the URL to use is therefore: `https://www.mysite.com/dokuwiki/_export/xhtml/sitemap`.

### Configuration file

The actual configuration file is in [YAML](https://en.wikipedia.org/wiki/YAML) format, an easy to read and configure file format.

This repository contains a sample file, which begins like this:

```
list: "listfile-or-url"
username: "HTTPuser"
password: "HTTPpassWd"
alternatives:
  - name: "html"
    pattern: "{base}{slug}"
    fileExt: ".html"
options:
  addFileExt: true
  defaultFileExt: ".html"
target: "target/file/path/"
base: "https://www.mysite.com/dokuwiki/"
textReplacements:
  - search: 'href="https://oldserver/'
    replace: 'href="https://newserver/'
    regex: false
...
```
The following discusses the entries in the file in more detail:

- **`list:`** – the source of the file list to read (see above). This can either be a local file name (relative to the script), or a remote address to load the file from (starting with `http://` or `https://`).

    Examples:
    > `list: "filelist.txt"`    
    > `list: "https://www.mysite.com/dokuwiki/_export/xhtml/sitemap"`

- **`username:`** and **`password:`** – if your site is protected by HTTP Basic authentication via the `.htaccess` configuration (recommended!) you can provide the username and password needed to access the site.

  These configurations are optional. Just omit them if you do not need authentication for your site.

- **`alternatives:`** – A list of alternative page versions to be downloaded. This can be used to download both the rendered HTML and the DokuWiki source code (via `{base}_export/raw/{slug}`). For most users, the default is probably the right setting here.
  
- **`options:`** – the following script configuration options:
  -  **`addFileExt:`** (boolean) – should the saved files have a file extension appended? (default: `true`)
  -  **`defaultFileExt:`** – which file extension to use if none is specified (default: `.html`)

- **`target:`** – the path to the directory where the downloaded files should be stored.

- **`base:`** – the base path to your wiki. Used to resolve relative URLs.

- **`textReplacements:`** – A list of search-replace configurations that will be applied to each downloaded page before saving it. This allows you to automate the cleanup process that is needed to make sure the site also works in its new location.
  Each entry in this list consists of three items (the first is always proceeded by a `-` hyphen, as in the sample file). These entries are:
    - **`search:`** – the text or RegEx search pattern to search for.
    - **`replace:`** – the text or RegEx replacement pattern to replace found occurences of the search pattern with (note: use Python-style patterns, ie. `\1` for the first matched sub-pattern, etc.)
    - **`regex:`** (boolean) – if `true`, RegEx search-patterns will be used, if `false` it is a plain-text search.
  There can be arbitrarily many text replacement groups in the file, but keep in mind that a very large number may slow down the script significantly.

## Calling the script

Use a command line interface to enter the directory in which the script and the config file are saved, then simply enter:
```
 python3 download_site.py
```
this will load the config file with the name `config.yaml` and process the site that is specified therein.

Alternatively, you can also pass the name of the config file as parameter, as in the following example:

```
 python3 download_site.py mysite1.yaml
```

## Sample replacement pattern
A collection of replacement pattern that you can adapt to your specific needs:
## Change links
Adapt all links to the `dokuwiki` sub-directory to the `static` dir instead:
```
  - search: 'href="/dokuwiki/'
    replace: 'href="/static/'
    regex: false
```
Say you run Dokuwiki on your local machine and use the script to publish on a server, then just replace the start of each URL:
```
  - search: 'href="http://localhost/dokuwiki/'
    replace: 'href="https://www.mysite.com/'
    regex: false
```

### Hide element
Hide a specific element (and all sub-elements) from view by adding the `hidden` attribute:
```
  - search: '<div class="tools group">'
    replace: '<div class="tools group" hidden>'
    regex: false
```

## Remove headers
To completely remove a line from the page headers (example: the contents link), use some simple RegEx that matches leading whitespaces (`\s`) as well as newline characters (`\r` and `\n`).
```
  - search: '\s*<link rel="contents" href[^>]*>\r?\n'
    replace: ''
    regex: true
```

## Static images
Copy the media directory (found in `data/media/`) to an appropriate place (e.g. `_media`) and simply change the image elements to point there:
```
  - search: '<img src="/dokuwiki/_media/'
    replace: '<img src="/static/_media/'
    regex: false
```

## Disable Taskrunner
The static site doesn't need to call the taskrunner. Simply comment it out:
```
  - search: '<img src="/edit/lib/exe/taskrunner.php([^\"]*)" width="2" height="1" alt="" />'
    replace: '<!--img src="/edit/lib/exe/taskrunner.php\1" width="2" height="1" alt="" /-->'
    regex: true
```
