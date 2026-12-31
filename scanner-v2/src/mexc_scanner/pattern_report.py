"""Optional shadow worker and bounded read projection. No signal ledger access."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from . import ai_bridge
from .validation_evidence import BAR, expected_open

FILE = 'pattern-shadow.json'
PAGE = 10
VERSION = 'pf-shadow-1'


def current(report, now):
    clock = datetime.fromisoformat(report['as_of'])
    delay = report['publication_delay_seconds']
    return (0 <= (now - clock).total_seconds() <= ai_bridge.ACTION_MAX_AGE
            and expected_open(now, delay) + BAR == datetime.fromisoformat(report['close']))


def build(directory, *, publish=False, archive=False):
    """Opt-in separate worker: never block the real scan, never touch its snapshot."""
    if archive and not publish:
        raise ValueError('archive requires local publication')
    from .pattern_first import screen
    digest, s = ai_bridge.snapshot(directory)
    report = dict(screen(s), snapshot=digest, publication_delay_seconds=s['publication_delay_seconds'])
    now = datetime.now(timezone.utc)
    report['published_at'] = now.isoformat()
    if not current(report, now):
        raise ValueError('stale snapshot')
    if publish:
        payload = ai_bridge.canonical(report)
        path = directory / FILE
        with NamedTemporaryFile('w', dir=directory, encoding='utf-8', delete=False) as handle:
            tmp = Path(handle.name)
            try:
                handle.write(payload)
                handle.flush()
                if ai_bridge.snapshot(directory)[0] != digest:
                    raise ValueError('snapshot mismatch')
                if archive:
                    # Same filesystem, immutable by convention, never replace the first
                    # cohort with a discretionary rerun. The reader only sees complete JSON.
                    folder = directory / 'pattern-holdout'
                    folder.mkdir(mode=0o700, exist_ok=True)
                    close = datetime.fromisoformat(report['close']).strftime('%Y%m%dT%H%MZ')
                    frozen = folder / (close + '.json')
                    os.link(tmp, frozen)
                os.replace(tmp, path)
            finally:
                tmp.unlink(missing_ok=True)
    return report


def page(directory, digest, offset):
    """Do not import the pandas pattern engine into the small HTTP service."""
    if not re.fullmatch('[a-f0-9]{64}', digest) or type(offset) is not int or offset < 0:
        raise ValueError('invalid page')
    found, s = ai_bridge.snapshot(directory)
    if digest != found:
        raise ValueError('snapshot mismatch')
    payload = (directory / FILE).read_bytes()
    report = json.loads(payload)
    if not isinstance(report, dict) or report.get('version') != VERSION:
        raise ValueError('invalid report version')
    required = {'snapshot','as_of','close','publication_delay_seconds','published_at',
                'shadow_only','trade_eligible','items','matches'}
    if (not required.issubset(report) or report['trade_eligible'] is not False
            or not isinstance(report['items'], list)):
        raise ValueError('invalid report')
    if (report['snapshot'] != digest or report['as_of'] != s['as_of']
            or report['publication_delay_seconds'] != s['publication_delay_seconds']):
        raise ValueError('snapshot mismatch')
    now = datetime.now(timezone.utc)
    published = datetime.fromisoformat(report['published_at'])
    if not datetime.fromisoformat(s['as_of']) <= published <= now or not current(report, now):
        raise ValueError('stale snapshot')
    items = report.pop('items')
    if (report['shadow_only'] is not True or len(items) != report['matches']
            or (offset and offset >= len(items))):
        raise ValueError('invalid report')
    end = offset + PAGE
    if ai_bridge.snapshot(directory)[0] != digest:
        raise ValueError('snapshot changed')
    if not current(report, datetime.now(timezone.utc)):
        raise ValueError('stale snapshot')
    return dict(report, items=items[offset:end], offset=offset,
                report_id=sha256(payload).hexdigest(), next_offset=end if end < len(items) else None)


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, required=True)
    parser.add_argument('--publish', action='store_true', help='Atomically stage the local research sidecar only')
    parser.add_argument('--archive', action='store_true',
                        help='Also freeze first report per close for later evaluation; requires --publish')
    args = parser.parse_args()
    result = build(args.directory, publish=args.publish, archive=args.archive)
    if args.publish:
        result.pop('items')
    print(ai_bridge.canonical(result))


if __name__ == '__main__':
    main()
