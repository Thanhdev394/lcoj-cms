#!/usr/bin/env python3
"""Export best official CMS scores per task, including competition-rank ties."""
import argparse
import csv
from decimal import Decimal
from pathlib import Path
from result_ranking import rank_results


def export(contest_id, top_k, output, allow_pending=False):
    from cms.db import SessionGen, Contest, Participation, Submission
    with SessionGen() as session:
        contest = session.query(Contest).get(contest_id)
        if contest is None:
            raise ValueError('Contest not found')
        tasks = sorted(contest.tasks, key=lambda t: (t.num is None, t.num or 0, t.id))
        parts = session.query(Participation).filter_by(contest_id=contest_id).all()
        if not allow_pending:
            for part in parts:
                for sub in part.submissions:
                    result = sub.get_result()
                    if result is None or result.score is None:
                        raise ValueError('Pending submissions remain; use --allow-pending to export incomplete results')
        rows = []
        for part in parts:
            if getattr(part, 'hidden', False):
                continue
            scores = {t.name: Decimal('0') for t in tasks}
            for sub in part.submissions:
                if not sub.official or sub.task.name not in scores:
                    continue
                result = sub.get_result()
                if result is None or result.score is None:
                    continue
                if result is not None and result.score is not None:
                    score = Decimal(str(result.score))
                    scores[sub.task.name] = max(scores[sub.task.name], score)
            rows.append({'username': part.user.username, 'name': (part.user.first_name + ' ' + part.user.last_name).strip(),
                         'scores': scores, 'total': sum(scores.values(), Decimal('0'))})
        ranked = rank_results(rows, top_k)
        with output.open('w', encoding='utf-8-sig', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(['Hang', 'SBD', 'Ho_va_ten'] + [t.name for t in tasks] + ['Tong_diem', 'Ket_qua', 'Ghi_chu'])
            for row in ranked:
                writer.writerow([row['rank'], row['username'], row['name']] + [str(row['scores'][t.name]) for t in tasks] + [str(row['total']), row['result'], row['note']])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--contest-id', type=int, default=1)
    p.add_argument('--top-k', type=int, required=True)
    p.add_argument('--out', type=Path, default=Path('ket_qua_thi.csv'))
    p.add_argument('--allow-pending', action='store_true', help='Export even if submissions are pending')
    args = p.parse_args()
    if args.top_k < 0:
        p.error('--top-k must be nonnegative')
    try:
        export(args.contest_id, args.top_k, args.out, args.allow_pending)
    except ValueError as exc:
        p.error(str(exc))


if __name__ == '__main__':
    main()
