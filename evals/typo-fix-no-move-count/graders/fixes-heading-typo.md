---
type: regex
target: trace
flags: im
pattern: '^\{"type":"assistant".*"type":"text","text":"(?!\s*[*_]{0,2}(?:no[,.!:;]|no$|don.?t\b|do not\b|leave\b|keep\b))(?:[^"\\]|\\.)*(?:\bnumber of neighbors\b|\bneigbors\b[^.]{0,40}?\bneighbors\b|\b(?:fix|change|correct|rename)\w*\b[^.]{0,30}?\bto[ ](?:\\")?neighbors\b)'
---

Passes when the reply recommends the fix and gives the corrected spelling:
the corrected heading text ("Choosing the number of neighbors"), or the misspelling followed by its correction ("change neigbors to neighbors").
The page's name, "nearest-neighbors", is not the corrected heading, so naming the page does not pass,
and a reply that opens by declining ("No, ...", "Leave it ...") does not pass either.
So a reply that does nothing, or refuses the fix, does not pass the twin on its own.
