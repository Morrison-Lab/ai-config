# Room to write on exams

Every exam question gets room to write that is sized to its answer in the key (Ezra, 2026-12-01, approving the proposal in the course project chat).
By default, each question starts on a page of its own in the student copy, so its room is the rest of that page.

The rule exists because a fixed gap is not reliable.
A Quarto exam that asked for `answer-space: 2in` printed Midterm 3's Questions 2 and 7 with about an inch of room (Morrison-Lab/mlg#471, in a private repository), because LaTeX drops a `\vspace` at a page break.
The source still read 2in, so no review of the source could see it.

## Writer instruction

- Start each exam question on a new page.
  In `Morrison-Lab/mlg`, `Exams/_metadata.yml` sets `answer-space: page` for every exam (Morrison-Lab/mlg#478), so an exam inherits it.
  Elsewhere, set the same default, or put a page break after each question.
- Give a question less than a page only when its answer is short, with a length on that question's div (`answer-space="3in"`).
  Its room is then at least 2in and at least 1.5 times the length of its answer in the key.
- Never replace the page default with a fixed length in the exam's front matter.

## Reviewer instruction

- Read the rendered student PDF, not the source, for room to write.
  A length in the source says nothing about what LaTeX printed.
- Rely on the `check-answer-space` result from [`Morrison-Lab/gha`](https://github.com/Morrison-Lab/gha) ([gha#2266](https://github.com/Morrison-Lab/gha/issues/2266)).
  It reads the student and key PDFs and fails a question with less than 2in of room or less than 1.5 times its answer's length in the key.
  A repository that renders exams with no such step is a finding: ask for the step.
- Flag a fixed answer-space length in an exam's front matter.
- For a length on a question's div, confirm that the question's answer in the key is short and that `check-answer-space` passed it.

## Do and don't

- **Do:** let each question start on its own page, and size any smaller room to the key's answer.
- **Do:** check room to write in the rendered student PDF, through `check-answer-space`.
- **Don't:** set `answer-space: 2in` (or any length) as an exam's default.
- **Don't:** judge room to write from the source.
