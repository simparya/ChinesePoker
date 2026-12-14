"""Read the single inline game script and initial controls from the checked-in page."""
from html.parser import HTMLParser
import json
from pathlib import Path


class PublicPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.controls = {}
        self.script = None
        self.in_script = False

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if 'id' in attributes:
            self.controls[attributes['id']] = {
                'disabled': 'disabled' in attributes, 'hidden': 'hidden' in attributes,
            }
        if tag == 'script':
            if 'src' in attributes or self.script is not None:
                raise ValueError('Expected one inline game script')
            self.in_script = True
            self.script = ''

    def handle_data(self, data):
        if self.in_script:
            self.script += data

    def handle_endtag(self, tag):
        if tag == 'script':
            self.in_script = False


def parse_page(html):
    page = PublicPage()
    page.feed(html)
    page.close()
    if page.in_script or not (page.script or '').strip():
        raise ValueError('Expected a complete inline game script')
    return {'script': page.script, 'controls': page.controls}


def public_page():
    path = Path(__file__).resolve().parents[1] / 'public_web/index.html'
    return parse_page(path.read_text(encoding='utf-8'))


if __name__ == '__main__':
    print(json.dumps(public_page()))
