#!/usr/bin/env node
/**
 * Fail-closed PR Evidence, Diff & Test Report Validator for Adv Notebook.
 *
 * Usage:
 *   node scripts/ci/verify-pr-evidence.mjs [--pr-body <file>] [--diff <file>] [--test-report <file>]
 */

import fs from "node:fs";
import path from "node:path";
import process from "node:process";

const REQUIRED_PR_SECTIONS = [
  "Acceptance Evidence",
  "Before-Fix / Negative-Case Proof",
  "Exact Commands & Results",
  "Checklist",
];

const MASTER_TRACKER_AUTOCLOSE_RE =
  /\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(?:4|5)\b/i;

const FORBIDDEN_DIFF_PATTERNS = [
  {
    name: "hidden-test-skip-or-only",
    re: /\b(?:it|test|describe)\.(?:skip|only)\s*\(|@pytest\.mark\.skip\b|pytest\.skip\s*\(/,
    scope: "all",
  },
  {
    name: "continue-on-error-true",
    re: /^\s*continue-on-error\s*:\s*true\b/i,
    scope: "workflow",
  },
  {
    name: "unresolved-todo-or-fixme",
    re: /\b(?:TODO|FIXME)\b/,
    scope: "source",
  },
  {
    name: "spoofable-identity-or-role-header",
    re: /headers\.(?:get\s*\(\s*|[\[])['"]x-(?:actor-roles|actor-permissions|actor-id)['"]/i,
    scope: "api",
  },
  {
    name: "non-cryptographic-hash",
    re: /\b(?:fnv1a|2166136261|16777619|hashlib\.md5|createHash\s*\(\s*['"]md5['"]\s*\))\b/i,
    scope: "source",
  },
];

export function validatePrBody(body) {
  const errors = [];
  if (!body || !body.trim()) {
    return ["PR body is empty."];
  }
  for (const section of REQUIRED_PR_SECTIONS) {
    if (!body.toLowerCase().includes(section.toLowerCase())) {
      errors.push(`Missing required PR section: "${section}".`);
    }
  }
  if (MASTER_TRACKER_AUTOCLOSE_RE.test(body)) {
    errors.push(
      'Forbidden auto-close keyword targeting master tracker #4/#5; use "Part of #<tracker> (<FEATURE_IDs>)".'
    );
  }
  const unchecked = body.match(/^\s*-\s*\[\s\]\s+.+$/gm);
  if (unchecked && unchecked.length > 0) {
    errors.push(`Found ${unchecked.length} unchecked checklist item(s) in PR body.`);
  }
  const proofIdx = body.toLowerCase().indexOf("before-fix / negative-case proof");
  if (proofIdx !== -1) {
    const snippet = body.slice(proofIdx, proofIdx + 400).trim();
    if (snippet.length < 45 || /\[tbd\]|\[insert|n\/a/i.test(snippet)) {
      errors.push("Before-Fix / Negative-Case Proof section is empty or placeholder.");
    }
  }
  return errors;
}

export function validateDiff(diffText) {
  const errors = [];
  if (!diffText) {
    return errors;
  }
  let currentFile = "";
  const lines = diffText.split(/\r?\n/);
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i];
    if (line.startsWith("+++ b/")) {
      currentFile = line.slice(6).trim();
      continue;
    }
    if (!line.startsWith("+") || line.startsWith("+++")) {
      continue;
    }
    const added = line.slice(1);
    const isTestFile =
      currentFile.startsWith("tests/") ||
      currentFile.endsWith(".test.mjs") ||
      currentFile.endsWith(".test.ts") ||
      currentFile.endsWith(".test.tsx");
    const isValidatorSelf = currentFile === "scripts/ci/verify-pr-evidence.mjs";
    const isDocs = currentFile.startsWith("docs/") || currentFile.endsWith(".md");
    const isWorkflow = currentFile.startsWith(".github/workflows/");
    const isApi = currentFile.startsWith("api/routers/");
    const isSource = !isDocs && !isValidatorSelf && !isTestFile;

    if (isValidatorSelf) {
      continue;
    }

    for (const rule of FORBIDDEN_DIFF_PATTERNS) {
      if (rule.scope === "workflow" && !isWorkflow) continue;
      if (rule.scope === "api" && !isApi) continue;
      if (rule.scope === "source" && !isSource) continue;
      if (rule.scope === "all" && isDocs) continue;
      if (rule.re.test(added)) {
        errors.push(`${rule.name} detected in ${currentFile || "<unknown>"}: ${added.trim()}`);
      }
    }
  }
  return errors;
}

export function validateTestReport(report) {
  const errors = [];
  if (!report || typeof report !== "object") {
    return ["Test report JSON is missing or invalid."];
  }
  const total = Number(report.total ?? report.numTotalTests ?? 0);
  const passed = Number(report.passed ?? report.numPassedTests ?? 0);
  const failed = Number(report.failed ?? report.numFailedTests ?? 0);
  const skipped = Number(report.skipped ?? report.numPendingTests ?? 0);
  const errorsCount = Number(report.errors ?? 0);

  if (!Number.isFinite(total) || total <= 0) {
    errors.push("Test report has 0 executed tests.");
  }
  if (failed > 0 || errorsCount > 0) {
    errors.push(`Test report has failures (failed=${failed}, errors=${errorsCount}).`);
  }
  if (skipped > 0) {
    errors.push(`Test report has skipped tests (skipped=${skipped}).`);
  }
  if (total > 0 && passed !== total) {
    errors.push(`Not all tests passed (passed=${passed}, total=${total}).`);
  }
  return errors;
}

function parseArgs(argv) {
  const parsed = { prBody: null, diff: null, testReport: null };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "--pr-body") parsed.prBody = argv[++i];
    else if (arg === "--diff") parsed.diff = argv[++i];
    else if (arg === "--test-report") parsed.testReport = argv[++i];
  }
  return parsed;
}

function main() {
  const args = parseArgs(process.argv.slice(2));
  if (!args.prBody && !args.diff && !args.testReport) {
    console.error(
      "Usage: verify-pr-evidence.mjs [--pr-body <file>] [--diff <file>] [--test-report <file>]"
    );
    process.exit(2);
  }
  const allErrors = [];
  if (args.prBody) {
    const content = fs.readFileSync(path.resolve(args.prBody), "utf8");
    allErrors.push(...validatePrBody(content));
  }
  if (args.diff) {
    const content = fs.readFileSync(path.resolve(args.diff), "utf8");
    allErrors.push(...validateDiff(content));
  }
  if (args.testReport) {
    const raw = fs.readFileSync(path.resolve(args.testReport), "utf8");
    let parsed;
    try {
      parsed = JSON.parse(raw);
    } catch {
      allErrors.push("Test report file is not valid JSON.");
    }
    if (parsed !== undefined) {
      allErrors.push(...validateTestReport(parsed));
    }
  }
  if (allErrors.length > 0) {
    console.error("VERIFICATION GATE FAILED:");
    for (const err of allErrors) {
      console.error(`  - ${err}`);
    }
    process.exit(1);
  }
  console.log("VERIFICATION GATE PASSED");
}

if (import.meta.url === `file://${process.argv[1]}`) {
  main();
}
