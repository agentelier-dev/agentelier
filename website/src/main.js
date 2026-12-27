// ABOUTME: Connects video playback and installation choices to the landing page controls.
// ABOUTME: Uses Motion for short transitions while respecting reduced motion preferences.
import { animate, inView } from "motion";

const reduced = matchMedia("(prefers-reduced-motion: reduce)");
const select = (selector) => document.querySelector(selector);
const all = (selector) => [...document.querySelectorAll(selector)];

function enter(element, distance = 8) {
  if (!reduced.matches)
    animate(
      element,
      { opacity: [0.5, 1], y: [distance, 0] },
      { duration: 0.32, ease: [0.22, 1, 0.36, 1] },
    );
}

enter(".orchestra", 14);
if (!reduced.matches) {
  inView(
    ".theatre figure, .episodes, .instructions, .setup, .details h2",
    (element) => {
      enter(element, 14);
    },
  );
}
const videos = all("#screen video");
const episodes = all("[data-film]");

function play(index) {
  episodes.forEach((button, i) => {
    button.setAttribute("aria-pressed", i === index);
    if (i !== index) videos[i].pause();
    videos[i].hidden = i !== index;
  });
  const film = videos[index];
  enter(film);
  film.play().catch(() => film.focus({ preventScroll: true }));
}

episodes.forEach((button, i) =>
  button.addEventListener("click", () => play(i)),
);
select(".watch").addEventListener("click", () => play(0));

const platforms = {
  codex: {
    name: "Codex",
    prefix: "$agentelier:relay",
    commands: select("#commands").textContent,
  },
  claude: {
    name: "Claude Code",
    prefix: "/agentelier:relay",
    commands:
      "claude plugin marketplace add agentelier-dev/agentelier\nclaude plugin install agentelier@agentelier",
  },
  antigravity: {
    name: "Antigravity",
    prefix: "Use the relay skill.",
    commands:
      "git clone https://github.com/agentelier-dev/agentelier.git\ncd agentelier\npython3 scripts/install_agy.py",
  },
  grok: {
    name: "Grok Build",
    prefix: "Use the relay skill.",
    commands:
      "git clone https://github.com/agentelier-dev/agentelier.git\ncd agentelier\npython3 scripts/install_grok.py\ngrok plugin install 'agentelier-dev/agentelier#plugins/agentelier' --trust",
  },
};
const appButtons = all(".platform button");
const peerNames = new Intl.ListFormat("en-GB");
const status = select("#status");
function chooseApp(id) {
  const { name, prefix, commands } = platforms[id];
  const peers = Object.values(platforms)
    .filter((app) => app.name !== name)
    .map((app) => app.name);
  for (const button of appButtons)
    button.setAttribute("aria-pressed", button.dataset.app === id);
  select("#host").textContent = name;
  select("#commands").textContent = commands;
  for (const hint of all(".hint")) hint.hidden = hint.dataset.for !== id;
  const copy = select('[data-copy="commands"]');
  if (id === "grok") copy.setAttribute("aria-describedby", "grok-trust");
  else copy.removeAttribute("aria-describedby");
  select("#prompt").textContent =
    `${prefix} Ask ${peerNames.format(peers)} to review a boarding rule. We have ten seats and groups of six, five and five in line. Keep each group together. Who should board and why?`;
  status.textContent = `Showing instructions for ${name}.`;
  enter("#commands");
  enter("#prompt");
}
all("[data-app]").forEach((item) =>
  item.addEventListener("click", () => chooseApp(item.dataset.app)),
);

for (const button of all("[data-copy]")) {
  let reset;
  button.addEventListener("click", async () => {
    const block = document.getElementById(button.dataset.copy);
    const label = button.querySelector("span");
    clearTimeout(reset);
    try {
      await navigator.clipboard.writeText(block.textContent);
      label.textContent = "Copied";
      status.textContent = "Copied " + button.dataset.copy + " to clipboard.";
    } catch {
      const range = document.createRange();
      range.selectNodeContents(block);
      const selection = getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      label.textContent = "Press ⌘C";
      status.textContent = "Text selected. Copy it with Command C.";
    }
    reset = setTimeout(() => {
      label.textContent = "Copy";
    }, 2300);
  });
}
