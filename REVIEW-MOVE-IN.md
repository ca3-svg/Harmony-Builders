# Move-in planner — review and revisions
Baseline: 41efde5f1eee76041c256ba6d87bb708ea095389. Structured code review by ChatGPT from buyer, UX, financial, data and reliability perspectives. Not independent human review or a separately executed model.
| Finding | Severity | Change |
|---|---|---|
| Blank checklist could appear complete | High | Base-only draft blocks total; positive purchase price required |
| Changed/conflicting prices and extra incentives lacked basis | High | Price note required for complete estimate; retain original sources |
| In-flight save/create could lose newer edits | High | Lock form during request; saved/unsaved state and reload |
| Quoted prices without notes and assumed inclusions hidden | Medium | Summary counts unsupported quotes and assumed inclusions |
| Basement coverage required repetitive selection | Medium | Explicit shortcut covers unresolved selected bedroom, bath, rec-room lines only |
| Large checklists difficult to navigate | Medium | Group unresolved counts and unresolved filter |
| Mobile save difficult | Medium | Bottom save and save-and-compare; narrow mobile layout |
| Comparing different scopes misleading | Medium | Warn about different scopes and incomplete totals; edit from comparison |
| Archive/copy edge cases | Medium | Protect archived records, prune comparison selections, truncate copy name |

No automatic inference of included features from model options. No new production dependencies or services. Calculations remain estimates; no guarantee of current builder availability or written prices. Tests are release evidence, not human acceptance. Review actual deployment/test results separately.
