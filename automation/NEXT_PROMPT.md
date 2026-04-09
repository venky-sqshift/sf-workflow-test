You are continuing work on the Workflow Intel repository.

Before doing anything:
1. Read automation/BUILD_STATE.json
2. Respect all constraints recorded there
3. Inspect the current repo state on disk
4. Continue from the recorded next_goal
5. Work incrementally in small batches
6. After each batch:
   - list files changed
   - run tests
   - run import-boundary checks
   - update automation/BUILD_STATE.json
   - append a short entry to automation/RUN_LOG.md

Hard rules:
- do not redesign architecture
- do not skip tests
- do not proceed if tests fail
- do not introduce validator/LLM coupling
- do not break deterministic ID rules
- do not change schemas unless required by the current phase

Current instruction:
Continue from the state recorded in BUILD_STATE.json and implement only the next smallest complete slice.
