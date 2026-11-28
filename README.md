# ReplicationIssueTracker
Built a Python monitoring script that compares each table's daily data load against its trailing 30-day baseline to see where today's volume falls on the bell curve. Tables whose load deviates more than 2 standard deviations from the mean are flagged as potential replication issues, improving data quality, accuracy, and issue detection speed.
