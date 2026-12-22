# LightRAG parent-child chunker

This plugin keeps section headings with the passages LightRAG retrieves.
For example, a passage under `# Operations` and `## Backups` starts with
`[Parent: Operations > Backups]`. For text without headings, the chunker
uses the first nonempty line of the parent as a context label.

## Install

Use Python 3.11 or newer. From this checkout, install into the same
environment as a LightRAG build that provides `lightrag.chunker.registry`.

```sh
python -m pip install .
```

Select `parent_child` in the host's chunker configuration. The plugin
registers through the `lightrag.chunkers` entry point. Installing the
plugin alone does not install LightRAG.

## Try it directly

```python
from lightrag.utils import TiktokenTokenizer
from lightrag_parent_child_chunker.chunker import chunk_parent_child

text = "# Operations\n## Backups\nKeep a weekly copy offsite."
chunks = chunk_parent_child(TiktokenTokenizer(), text)
for chunk in chunks:
    print(chunk["chunk_order_index"], chunk["tokens"], chunk["content"])
```

The chunker splits long sections recursively, preferring paragraph and
line breaks before finer boundaries. It returns child chunks in document
order, with a zero-based index and a token count that includes the prefix.

| Setting | Default (tokens) | Purpose |
| --- | ---: | --- |
| `PARENT_CHUNK_SIZE` (environment) | 4000 | Parent section limit, raised to at least the child size |
| `chunk_token_size` (argument) | 512 | Child size limit including context |
| `chunk_overlap_token_size` (argument) | 64 | Requested overlap within a parent, limited by available space |

## Tests

With the plugin, compatible LightRAG host and pytest installed, run
`python -m pytest -q` from the repository root.

## License

[MIT](LICENSE)
