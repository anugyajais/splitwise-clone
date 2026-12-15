"""The CSV importer (DECISIONS.md D1, D10-D12; spec in docs/import-anomalies.md).

reading   - read the upload into raw rows, exactly as written
dates     - date parsing and date-run inference (anomalies 13-15)
names     - matching imported names to group members (11, 12, 18)
analysis  - every other detector; proposes a fix for each row
review    - approve, edit, reject, approve a date run, map names, commit, discard
report    - the import report
"""
