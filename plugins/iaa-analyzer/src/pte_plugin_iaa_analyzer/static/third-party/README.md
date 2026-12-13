# Third-party files of the diff viewer

Copied unchanged from the npm packages, so that the diff viewer works without access to public CDNs:

| File | Package | License |
| --- | --- | --- |
| `diff.min.js` | `diff@5.2.0` (`dist/diff.min.js`) | BSD-3-Clause, `diff.LICENSE` |
| `prism-core.min.js`, `prism-markup.min.js` | `prismjs@1.30.0` (`components/`) | MIT, `prism.LICENSE` |
| `prism.min.css` | `prismjs@1.30.0` (`themes/prism.min.css`) | MIT, `prism.LICENSE` |

To update, replace the files with those of a newer package version and change the versions here and in the docstring of `_THIRD_PARTY_URL` in `routes.py`.
