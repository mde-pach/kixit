# Add a section to the report

The report takes extra sections from your own jobs. Write Markdown to a file and upload it as an
artifact whose name starts with `report-section-`:

```yaml
bench:
  runs-on: ubuntu-latest
  steps:
    - uses: actions/checkout@v7
    - run: |
        mkdir -p bench
        printf '> [!NOTE]\n> #### Benchmarks\n> - parse: %s ms\n' "$(./bench.sh)" > bench/bench.md
    - uses: actions/upload-artifact@v7
      with: {name: report-section-bench, path: bench}
```

Then add the job to the report's `needs` in `ci.yml`, so the report waits for it:

```yaml
report:
  needs: [checks, build, bench]
```

The report adds each section as it is, after its own cards, ordered by artifact name. Using the
same alert-card shape (`> [!NOTE]`, a `####` title, short bullets) keeps it consistent.

!!! note
    Running `uvx kixit python-lib` again rewrites `ci.yml`, including the report's `needs`; check
    the diff before confirming.
