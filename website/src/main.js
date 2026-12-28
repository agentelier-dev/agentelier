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
const requests = all(".requests p");
const examples = all("#films figcaption a");
const poster = select("#play-film");
const filmError = select("#film-error");
let current;

function showFilm(index) {
  current = videos[index];
  episodes.forEach((button, i) => {
    button.setAttribute("aria-pressed", i === index);
    if (i !== index) videos[i].pause();
    videos[i].hidden = i !== index;
    requests[i].setAttribute("aria-hidden", i !== index);
    examples[i].hidden = i !== index;
  });
}

function showPoster() {
  poster.hidden = false;
  current.controls = false;
  poster.style.backgroundImage = `url("${current.poster}")`;
  const action = current.ended ? "Replay" : "Play";
  poster.setAttribute(
    "aria-label",
    `${action} “${current.getAttribute("aria-label")}”`,
  );
}

function play() {
  const film = current;
  const { top, bottom } = film.getBoundingClientRect();
  if (top < 0 || bottom > innerHeight) film.scrollIntoView({ block: "center" });
  const focusPlayer = document.activeElement.matches("#play-film, .watch");
  film.controls = true;
  poster.hidden = true;
  filmError.hidden = true;
  if (focusPlayer) film.focus({ preventScroll: true });
  enter(film);
  if (film.error) film.load();
  film.play().catch((error) => {
    if (film !== current || error.name === "AbortError") return;
    filmError.querySelector("a").href = film.src;
    filmError.hidden = false;
  });
}

showFilm(
  new URLSearchParams(location.search).get("film") === "handover" ? 1 : 0,
);
showPoster();
poster.addEventListener("click", play);
videos.forEach((film) =>
  film.addEventListener("ended", () => {
    if (film === current) showPoster();
  }),
);
episodes.forEach((button, i) =>
  button.addEventListener("click", () => {
    showFilm(i);
    play();
  }),
);
select(".watch").addEventListener("click", (event) => {
  event.preventDefault();
  play();
});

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
const status = select("#status");
function discussionPrompt(id) {
  const peer = id === "claude" ? "Codex" : "Claude Opus 5.6";
  return `${platforms[id].prefix} I want a 10-second Undo Send button in our email app. Discuss the implementation with ${peer}. What if I close the tab or refresh? Go back and forth until you agree on a plan. No code yet.`;
}
select("#prompt").textContent = discussionPrompt("codex");
function chooseApp(id) {
  const { name, commands } = platforms[id];
  for (const button of appButtons)
    button.setAttribute("aria-pressed", button.dataset.app === id);
  select("#host").textContent = name;
  select("#commands").textContent = commands;
  for (const hint of all(".hint")) hint.hidden = hint.dataset.for !== id;
  const copy = select('[data-copy="commands"]');
  if (id === "grok") copy.setAttribute("aria-describedby", "grok-trust");
  else copy.removeAttribute("aria-describedby");
  select("#prompt").textContent = discussionPrompt(id);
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
