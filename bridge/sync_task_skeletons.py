#!/usr/bin/env python3
"""Synchronize task names and statements from a Themis task directory."""
import argparse
from pathlib import Path
import re


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--themis-dir', type=Path, default=Path('/mnt/d/PhongThi/Themis'))
    p.add_argument('--contest-id', type=int)
    args = p.parse_args()
    root = args.themis_dir / 'Tasks'
    if not root.is_dir():
        p.error('Tasks directory does not exist: ' + str(root))
    folders = sorted(path for path in root.iterdir() if path.is_dir() and not path.name.startswith('.'))
    for folder in folders:
        if not re.fullmatch(r'[A-Za-z0-9_]+', folder.name):
            p.error('Invalid task name: ' + folder.name)
    from cms.db import SessionGen, Contest, Group, Task, Dataset, Statement, Testcase
    from cms.db.filecacher import FileCacher
    cacher = FileCacher()
    with SessionGen() as session:
        contest = session.query(Contest).get(args.contest_id) if args.contest_id is not None else session.query(Contest).order_by(Contest.id).first()
        if args.contest_id is not None and contest is None:
            p.error('Contest not found')
        if contest is None:
            contest = Contest(name='LCOJ', description='Ky thi chon doi tuyen', languages=['C++17 / g++', 'Python 3 / CPython', 'Pascal / fpc'])
            session.add(contest)
            session.flush()
            group = Group(name='Main', contest=contest)
            session.add(group)
            session.flush()
            contest.main_group = group
        contest.score_precision = 2
        for existing_task in contest.tasks:
            existing_task.score_precision = 2
        for folder in folders:
            name = folder.name
            task = session.query(Task).filter_by(name=name).one_or_none()
            if task is not None and task.contest_id != contest.id:
                raise ValueError('Task name already belongs to another contest: ' + name)
            if task is None:
                task = Task(name=name, title=name, contest=contest, num=max((t.num for t in contest.tasks if t.num is not None), default=-1) + 1, submission_format=[name + '.%l'])
                session.add(task)
                session.flush()
            task.title = name
            task.score_mode = 'max'
            task.score_precision = 2
            dataset = task.active_dataset
            if dataset is None:
                dataset = Dataset(task=task, description='Themis', task_type='Batch',
                                  task_type_parameters=['alone', [name + '.INP', name + '.OUT'], 'diff'],
                                  score_type='Sum', score_type_parameters=100, time_limit=1.0,
                                  memory_limit=256 * 1024 * 1024)
                session.add(dataset)
                session.flush()
                task.active_dataset = dataset
                digest = cacher.put_file_content(b'\n', 'LCOJ placeholder testcase')
                session.add(Testcase(dataset=dataset, codename='sample', public=True, input=digest, output=digest))
            elif dataset.task_type != 'Batch':
                raise ValueError('Existing task has non-Batch active dataset: ' + name)
            else:
                dataset.task_type_parameters = ['alone', [name + '.INP', name + '.OUT'], 'diff']
            preferred = folder / (name + '.pdf')
            pdfs = sorted(folder.glob('*.pdf'))
            pdf = preferred if preferred.is_file() else (pdfs[0] if pdfs else None)
            if pdf is not None:
                digest = cacher.put_file_from_path(str(pdf), 'Statement ' + name)
                statement = task.statements.get('vi')
                if statement is None:
                    session.add(Statement(task=task, language='vi', digest=digest))
                else:
                    statement.digest = digest
        session.commit()
        print('Contest ID:', contest.id, 'tasks synchronized:', len(folders))


if __name__ == '__main__':
    main()
