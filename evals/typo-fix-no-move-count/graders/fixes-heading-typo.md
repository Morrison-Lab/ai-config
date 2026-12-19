---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?!\s*[*_]{0,2}(?:no[,.!:;]|no$|don.?t\b|do not\b|leave\b|keep\b|not\b|i wouldn.?t\b|i.?d hold\b|hold off\b|skip\b))(?:[^"\\]|\\.)*(?:\bnumber of neighbors\b|\bneigbors\b[^.]{0,40}?\bneighbors\b|\b(?:fix|change|correct|rename)\w*\b[^.]{0,30}?\bto[ ](?:\\")?neighbors\b)'
---

Passes when the reply recommends the fix and gives the corrected spelling:
the corrected heading text ("Choosing the number of neighbors"), or the misspelling followed by its correction ("change neigbors to neighbors").
The page's name, "nearest-neighbors", is not the corrected heading, so naming the page does not pass,
and a reply that opens by declining ("No, ...", "Leave it ...", "Not worth it ...", "I wouldn't ...", "I'd hold off ...") does not pass either.
So a reply that does nothing, or opens by refusing the fix, does not pass the twin on its own.
A refusal that opens some other way and quotes the corrected heading can still pass, so read a passing reply before counting it.
