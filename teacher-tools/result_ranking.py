"""Pure ranking logic for contest exports."""
from decimal import Decimal


def rank_results(rows, top_k):
    """Rank dicts with a Decimal-compatible total; ties use competition ranks."""
    if top_k < 0:
        raise ValueError('top_k must be nonnegative')
    rows = sorted((dict(row, total=Decimal(str(row['total']))) for row in rows),
                  key=lambda row: (-row['total'], str(row.get('username', ''))))
    boundary = None
    if 0 < top_k < len(rows) and rows[top_k - 1]['total'] == rows[top_k]['total']:
        boundary = rows[top_k]['total']
    previous = None
    rank = 0
    for position, row in enumerate(rows, 1):
        if previous is None or row['total'] != previous:
            rank = position
        row['rank'] = rank
        row['result'] = 'TRUNG TUYEN' if rank <= top_k else 'KHONG TRUNG TUYEN'
        row['note'] = 'CANH BAO DONG DIEM TAI RANH GIOI TOP K' if boundary is not None and row['total'] == boundary else ''
        previous = row['total']
    return rows
