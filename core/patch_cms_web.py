#!/usr/bin/env python3
"""Patch the two known CMS 1.6 post-commit submission notifications."""
import argparse
from pathlib import Path

MARKER = '# LCOJ_PATCHED'
CALLS = {
    'cms/server/contest/handlers/tasksubmission.py': 'self.service.evaluation_service.new_submission(\n                submission_id=submission.id)',
    'cms/server/contest/handlers/api.py': 'self.service.evaluation_service.new_submission(submission_id=submission.id)',
}


def patch(root):
    # Validate every target first so an upstream change cannot yield a partial patch.
    updates = []
    for name, call in CALLS.items():
        path = root / name
        source = path.read_text(encoding='utf-8')
        if MARKER in source:
            continue
        if source.count(call) != 1:
            raise RuntimeError('Unexpected CMS handler; refusing to patch: ' + str(path))
        replacement = (MARKER + '\n            try:\n                ' +
                       call.replace('\n                ', '\n                    ') +
                       '\n            except Exception:\n                logger.exception("LCOJ: evaluation service notification failed")')
        new = source.replace(call, replacement)
        compile(new, str(path), 'exec')
        updates.append((path, new))
    for path, new in updates:
        path.write_text(new, encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cms-dir', type=Path, default=Path('/opt/cms'))
    patch(parser.parse_args().cms_dir)


if __name__ == '__main__':
    main()
