# Contributing

Start with a concrete dependency or recovery failure. Give the initial
files, the two client requests, the intervening change and the observation
that distinguishes a safe result. Reproduce it in a temporary directory.
Remove private source, session files, secrets and unrelated logs.

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
PYTHONPATH=src python3 -m fresh_state demo
```

Keep the install path offline. Add tests that check the protected file
contents as well as the status. For a new replayable operation, explain
all inputs and alias changes, the behavior on an interrupted evaluation
and what happens when any input cannot be checked.

The frozen experiment records the implementation it measured. Preserve
its original commit and results when extending the runtime. Describe
new measurements separately. For security-sensitive issues avoid posting
private workspace contents or reproduction steps containing sensitive data
in public discussions.
