// Run v6.1-R: show only nodes with semantic edges; isolated nodes remain stored.
MATCH (a:VMGPreview {run_id:'v6.1-role-recovery-001-private-role-recovery-01b54aa44a3c'})
      -[r]->
      (b:VMGPreview {run_id:'v6.1-role-recovery-001-private-role-recovery-01b54aa44a3c'})
WHERE r.run_id = 'v6.1-role-recovery-001-private-role-recovery-01b54aa44a3c'
RETURN a, r, b LIMIT 300;

// Original v6.1 exploratory view: includes catalog links in its own older run.
MATCH (a:VMGPreview {run_id:'v6.1-preview-001-private-v61-d22e0eed6747'})
      -[r]->
      (b:VMGPreview {run_id:'v6.1-preview-001-private-v61-d22e0eed6747'})
WHERE r.run_id = 'v6.1-preview-001-private-v61-d22e0eed6747'
RETURN a, r, b LIMIT 300;
