#!/bin/bash
# Compte eslint (erreurs/avertissements) par fichier : base 05787c1 vs worktree.
F="src/pages/BRValidationPage.tsx src/components/deliverables/reviewState.ts src/components/deliverables/review.tsx src/components/deliverables/ArchitectureView.tsx src/components/deliverables/UseCasesView.tsx src/components/deliverables/ReadableValue.tsx src/components/StructuredRenderer.tsx src/components/ValidationGatePanel.tsx src/components/ArchitectureReviewPanel.tsx src/components/DeliverableViewer.tsx src/components/MermaidRenderer.tsx src/components/deliverables/Coupable.tsx"
for tree in /tmp/correctifsA/base/frontend /root/workspace/wt-ui-correctifs/frontend; do
  echo "== $tree"
  cd $tree
  ex=""; for f in $F; do [ -f $f ] && ex="$ex $f"; done
  [ -f tests/brReviewCounts.test.ts ] && ex="$ex tests/brReviewCounts.test.ts"
  npx eslint -f json $ex 2>/dev/null | python3 -c "
import json,sys
for r in json.load(sys.stdin):
  print(f\"{r['errorCount']:3d} err {r['warningCount']:3d} warn  {r['filePath'].split('/frontend/')[1]}\")
"
done
