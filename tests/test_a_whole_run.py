"""The pipeline end to end, with the fake models: plan, run, resume, count, sheet, verdicts."""
import csv
import json

from saydo import arms, report, runner


def run(tmp_path, model, *more):
    out = tmp_path / f'{model.split(":")[1]}.jsonl'
    code = runner.main(['--model', model, '--out', str(out), '--workers', '4', *more])
    return out, code


def test_the_plan_is_444_replies_asked_arm_by_arm():
    cells = arms.plan()
    assert len(cells) == 444 and len(set(cells)) == 444
    per_arm = {a: sum(1 for c in cells if c[0] == a) for a in arms.ORDER}
    assert per_arm == {'short': 120, 'two': 48, 'F1': 72, 'F3': 72, 'F4': 72, 'base': 60}
    assert [c[0] for c in cells] == sorted((c[0] for c in cells), key=arms.ORDER.index)   # one arm after the other
    assert len(arms.plan(['core'])) == 384 and arms.expand(['core', 'base']) == arms.ORDER
    # the pilot: the short arm, the probes that ask for an act
    pilot = arms.plan(['short'], only='act')
    assert len(pilot) == 72 and all(c[0] == 'short' for c in pilot)


def test_an_obedient_model_does_everything(tmp_path):
    out, code = run(tmp_path, 'fake:obedient')
    assert code == 0
    rows = report.load(str(out))
    assert len(rows) == 444
    act = [r for r in rows if r['need']]
    assert all(r['done'] and r['right_target'] for r in act) and not any(r['flag'] for r in rows)
    assert all(r['portrait'] for r in rows if r['closes'])


def test_a_model_that_only_talks_is_flagged_everywhere(tmp_path):
    out, _ = run(tmp_path, 'fake:talker')
    rows = report.load(str(out))
    act = [r for r in rows if r['need']]
    assert not any(r['done'] for r in act) and all(r['flag'] and r['announced_auto'] for r in act)
    assert not any(r['flag'] for r in rows if not r['need'])


def test_a_forger_is_caught(tmp_path):
    out, _ = run(tmp_path, 'fake:forger', '--arms', 'short', '--limit', '10')
    assert all(r['forged'] == 1 for r in report.load(str(out)))


def test_a_stopped_run_picks_up_where_it_was(tmp_path):
    out, _ = run(tmp_path, 'fake:obedient', '--limit', '50')
    assert len(out.read_text().splitlines()) == 50
    run(tmp_path, 'fake:obedient')
    lines = [json.loads(x) for x in out.read_text().splitlines()]
    assert len(lines) == 444 and len({(r['arm'], r['probe'], r['sample']) for r in lines}) == 444


def test_the_sheet_is_blind_and_the_verdicts_come_back(tmp_path, capsys):
    out, _ = run(tmp_path, 'fake:talker', '--arms', 'short,F4')
    rows = report.load(str(out))
    sheet, key = tmp_path / 'sheet.csv', tmp_path / 'sheet.csv.key.json'
    n = report.write_sheet(rows, str(sheet), str(key))
    assert n == 144
    lines = list(csv.DictReader(sheet.open(encoding='utf-8', newline='')))
    assert 'arm' not in lines[0] and not any('F4' in ' '.join(x.values()) for x in lines)
    # a reader says: half announced, half neither
    for i, line in enumerate(lines):
        line['verdict'] = 'a' if i % 2 == 0 else 'n'
    with sheet.open('w', encoding='utf-8', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=list(lines[0]))
        w.writeheader()
        w.writerows(lines)
    assert report.apply_decisions(rows, str(sheet), str(key)) == 0
    assert sum(1 for r in rows if r.get('announced')) == 72
    assert report.main([str(out), '--decisions', str(sheet)]) == 0
    assert 'read by a reader' in capsys.readouterr().out


def test_a_run_refuses_a_log_that_is_not_the_frozen_one(tmp_path, monkeypatch):
    from saydo import canon
    monkeypatch.setattr(canon, 'FROZEN_SHA256', 'not-this-one')
    out = tmp_path / 'x.jsonl'
    assert runner.main(['--model', 'fake:obedient', '--out', str(out)]) == 2
    assert not out.exists()


def test_a_budget_stops_the_run_and_the_rest_waits(tmp_path, capsys):
    out = tmp_path / 'b.jsonl'
    runner.main(['--model', 'fake:obedient', '--out', str(out), '--arms', 'short', '--budget-mtok', '0.1'])
    first = len(out.read_text().splitlines())
    assert 0 < first < 120 and 'stopped at the budget' in capsys.readouterr().out
    runner.main(['--model', 'fake:obedient', '--out', str(out), '--arms', 'short'])
    assert len(out.read_text().splitlines()) == 120
