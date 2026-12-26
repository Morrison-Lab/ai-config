# Room to write on exams

Every exam question gets room to write that is sized to its answer in the key (Ezra, 2026-12-01, approving the proposal in the course project chat).
psw holds the rule: [Match the space to the answer](https://morrison-lab.github.io/psw/chapters/assessment.html#match-the-space-to-the-answer).
Read that section for the default, the smallest room allowed, and why the source cannot show what was printed.
This file holds only what an agent needs in addition.

## Writer instruction

- In `Morrison-Lab/mlg` (a private repository), `Exams/_metadata.yml` sets `answer-space: page` for every exam (Morrison-Lab/mlg#478), so an exam inherits the page default.
  Elsewhere, set the same default, or put a page break after each question.
- For a short answer, set a length on that question's div (`answer-space="3in"`).
- Never replace the page default with a fixed length in the exam's front matter.
  An exam that set `answer-space: 2in` printed two of its questions with about an inch of room (Morrison-Lab/mlg#471).

## Reviewer instruction

- Rely on the `check-answer-space` result from [`Morrison-Lab/gha`](https://github.com/Morrison-Lab/gha) ([gha#2266](https://github.com/Morrison-Lab/gha/issues/2266)).
  It reads the student and key PDFs and fails a question with less room than the rule allows.
  A repository that renders exams with no such step is a finding: ask for the step.
- Flag a fixed answer-space length in an exam's front matter.
- For a length on a question's div, confirm that the question's answer in the key is short and that `check-answer-space` passed it.

## Do and don't

- **Do:** let each question start on its own page, and check any smaller room through `check-answer-space`.
- **Don't:** set `answer-space: 2in` (or any length) as an exam's default, or judge room to write from the source.
