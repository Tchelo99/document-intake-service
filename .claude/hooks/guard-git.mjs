#!/usr/bin/env node
// PreToolUse guard for Bash/PowerShell: blocks commits on main, pushes to main,
// force pushes and merging pull requests. Fails open on any internal error so a
// bug here never blocks unrelated commands. Rules: .claude/rules/git-workflow.md
import { execFileSync } from "node:child_process";

const PROTECTED = new Set(["main", "master"]);
const FORCE_FLAGS = new Set(["--force", "-f", "--force-with-lease", "--force-if-includes"]);
const PUSH_OPTIONS_WITH_VALUE = new Set(["-o", "--push-option", "--repo", "--receive-pack", "--exec"]);

function readStdin() {
  return new Promise((resolve) => {
    let data = "";
    process.stdin.setEncoding("utf8");
    process.stdin.on("data", (chunk) => (data += chunk));
    process.stdin.on("end", () => resolve(data));
  });
}

function git(args, cwd) {
  try {
    return execFileSync("git", args, { cwd, encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }).trim();
  } catch {
    return null;
  }
}

function block(reason) {
  process.stderr.write(`Blocked by .claude/hooks/guard-git.mjs: ${reason}\nFollow .claude/rules/git-workflow.md (work on dev, open a pull request to main).\n`);
  process.exit(2);
}

function tokenize(segment) {
  return (segment.match(/"[^"]*"|'[^']*'|\S+/g) ?? []).map((t) => t.replace(/^["']|["']$/g, ""));
}

function branchName(ref) {
  return ref.replace(/^\+/, "").replace(/^refs\/heads\//, "");
}

function parseGit(tokens, cwd) {
  let i = 1;
  let dir = cwd;
  while (i < tokens.length && tokens[i].startsWith("-")) {
    if (tokens[i] === "-C" && tokens[i + 1]) {
      dir = tokens[i + 1];
      i += 2;
    } else if (tokens[i] === "-c" && tokens[i + 1]) {
      i += 2;
    } else {
      i += 1;
    }
  }
  return { subcommand: tokens[i], args: tokens.slice(i + 1), dir };
}

// Branch switches earlier in the same command line (`git switch dev && git commit`)
// have not run yet when the hook fires, so they are tracked here per directory.
const switchedBranch = new Map();

function currentBranch(dir) {
  return switchedBranch.get(dir) ?? git(["rev-parse", "--abbrev-ref", "HEAD"], dir);
}

function trackSwitch(subcommand, args, dir) {
  const createFlags = subcommand === "switch" ? ["-c", "-C", "--create", "--force-create"] : ["-b", "-B"];
  for (let i = 0; i < args.length; i += 1) {
    if (args[i] === "--") return;
    if (createFlags.includes(args[i]) && args[i + 1]) {
      switchedBranch.set(dir, args[i + 1]);
      return;
    }
    if (!args[i].startsWith("-")) {
      if (git(["rev-parse", "--verify", "-q", `refs/heads/${args[i]}`], dir) !== null) {
        switchedBranch.set(dir, args[i]);
      }
      return;
    }
  }
}

function hasCommits(dir) {
  return git(["rev-parse", "--verify", "-q", "HEAD"], dir) !== null;
}

function checkCommit(dir) {
  const branch = currentBranch(dir);
  if (branch && PROTECTED.has(branch) && hasCommits(dir)) {
    block(`commit on '${branch}'. Switch to dev first: git switch dev`);
  }
}

function checkPush(args, dir) {
  const positional = [];
  for (let i = 0; i < args.length; i += 1) {
    const arg = args[i];
    if (FORCE_FLAGS.has(arg) || arg.startsWith("--force-with-lease=")) block("force push");
    if (arg === "--mirror" || arg === "--all") block(`'git push ${arg}' would push ${[...PROTECTED].join("/")}`);
    if (PUSH_OPTIONS_WITH_VALUE.has(arg)) {
      i += 1;
      continue;
    }
    if (!arg.startsWith("-")) positional.push(arg);
  }

  const refspecs = positional.slice(1);
  const branch = currentBranch(dir);
  if (refspecs.length === 0) {
    if (branch && PROTECTED.has(branch)) block(`push from '${branch}'`);
    return;
  }
  for (const refspec of refspecs) {
    if (refspec.startsWith("+")) block("force push (+refspec)");
    const destination = refspec.includes(":") ? refspec.split(":")[1] : refspec;
    const target = branchName(destination === "HEAD" ? branch ?? "" : destination);
    if (PROTECTED.has(target)) block(`push to '${target}'`);
  }
}

function checkSegment(segment, cwd) {
  const tokens = tokenize(segment);
  if (tokens.length === 0) return;
  const program = tokens[0].replace(/\.exe$/i, "");

  if (program === "gh" && tokens[1] === "pr" && tokens[2] === "merge") {
    block("merging a pull request. The user reviews and merges.");
  }
  if (program !== "git") return;

  const { subcommand, args, dir } = parseGit(tokens, cwd);
  if (subcommand === "switch" || subcommand === "checkout") trackSwitch(subcommand, args, dir);
  if (subcommand === "commit") checkCommit(dir);
  if (subcommand === "push") checkPush(args, dir);
}

async function main() {
  const raw = await readStdin();
  const input = raw ? JSON.parse(raw) : {};
  const command = input?.tool_input?.command;
  if (typeof command !== "string") return;
  const cwd = input.cwd || process.cwd();
  for (const segment of command.split(/&&|\|\||[;\n|]/)) {
    checkSegment(segment.trim(), cwd);
  }
}

main().catch(() => process.exit(0));
