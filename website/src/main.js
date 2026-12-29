// ABOUTME: Connects video playback and prompt copying to the landing page controls.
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

const copy = select(".copy");
const prompt = select("#prompt");
const label = copy.querySelector("span");
const status = select("#status");
let reset;
copy.hidden = false;
copy.addEventListener("click", async () => {
  clearTimeout(reset);
  try {
    // WebKit can drop the space before the wrapped URL in innerText.
    const text = prompt.textContent.trim().replace(/\s+/g, " ");
    await navigator.clipboard.writeText(text);
    label.textContent = "Copied";
    status.textContent = "Install prompt copied.";
  } catch {
    const range = document.createRange();
    range.selectNodeContents(prompt);
    const selection = getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
    label.textContent = "Text selected";
    status.textContent = "Copy the selected prompt manually.";
  }
  reset = setTimeout(() => {
    label.textContent = "Copy prompt";
    status.textContent = "";
  }, 2300);
});
