# Instructions for Muse Code and other coding agents
Read objective.md, handbook/00_OVERVIEW.md, handbook/STATUS.md and the current milestone first.
The owner wants to implement the agent loop and verifier in later workshop-style sessions.
Do not replace TODOs with dummy success. Keep the demo separate from live execution.
Do not change workflow, public interfaces, or scope silently. Model IDs only in .env.example/.env.
Do not read .env values into logs or commit secrets. Never let runtime tools access ground_truth.
Update handbook/STATUS.md and CHANGELOG.md with every implemented milestone and test evidence.
Run python -m unittest discover -s tests and relevant new behavior tests.
No SAM. Do not embed arbitrary model-written code in the simulator or execute uploaded netlists.
Never declare the whole app complete because a UI demo works. No network tests in default CI.
