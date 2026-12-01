# forma-guides

The public edition feed for the Guides in Forma. It holds guide content only. The app downloads `edition.json` and sends nothing about its reader.

**Live feed:** https://yunbflex.github.io/forma-guides/edition.json

## How it works

`publish.py` (Python standard library only) runs every Tuesday on GitHub Actions and after each push to `main`.

1. It takes the next two sources for each subject from `sources.json`: MedlinePlus health topics, and published reviews a person chose, by PubMed Central ID.
2. It reads each one again. A paper is used only if its licence is CC BY, it isn't retracted or under an expression of concern, and every chosen sentence is still in its abstract word for word.
3. It writes those sentences, with attribution, to `public/edition.json` next to the curated articles and cards from `curated.json`.

No sentence is written or reworded by AI here. Forma writes a readable guide on the person's own device from these sentences and always shows them beside it.

If a source can't be reached, the item already published stays. If a source no longer qualifies, it goes. If too few pass, the run fails and the published edition stays as it is.

## Adding a paper

Each scheduled run lists papers worth a look in its job summary (also `python3 publish.py --candidates`). Nothing on that list reaches readers until someone adds it to `sources.json`:

- `pmcid`: the PubMed Central number
- `openings`: the first words of 3 to 9 sentences from the abstract, including one that states its limits where there is one
- `title`: optional; otherwise the paper's own title is used
- `teaser`: optional; which sentence (from 0) to show on the card
- `faithOnly`: optional; shown only when the reader has faith guides on

Add a PubMed Central number to `declined` to stop it being listed.

## Checks

```bash
python3 -m unittest discover -s tests
```

```bash
python3 publish.py
```

## Content licences

- MedlinePlus topics are in the public domain. Courtesy of MedlinePlus from the National Library of Medicine, which doesn't endorse this project.
- Sentences from papers are CC BY, by the authors named in each item, and link to the paper and the licence. Sentences were selected from the abstracts. The authors don't endorse this project.
- The curated articles and cards belong to Forma.

Nothing here is medical advice.
