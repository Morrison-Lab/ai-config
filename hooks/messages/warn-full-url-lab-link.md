[hook: warn-full-url-lab-link] This adds a full URL to a label on another lab site.
This repository has the filter for the short form, so write: {links}.

`[your words](@site:label)` links your own words.
A bare `@site:label` prints the label's number and page, such as "Definition 6 in Defining terms clearly".
The filter finds the page itself, so the link survives a move on the other site.

Keep the full URL if the other site publishes no `anchor-index.json`, or if that file does not list the label.
For a label on this repository's own site, write the ordinary `@label`.
Change only the links in lines you are editing anyway.
See "A label on another lab site" in shared/writing/definition-crossrefs.md.
