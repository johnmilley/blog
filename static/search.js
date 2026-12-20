// the site may be served from a folder; this script is at <site>/static/
const site = new URL("..", document.currentScript.src);
const input = document.querySelector("input[type=search]");
const results = document.getElementById("results");
const status = document.getElementById("status");
const posts = fetch(new URL("search.json", site)).then((r) => r.json());

async function search() {
  const words = input.value.toLowerCase().split(/\s+/).filter(Boolean);
  let all;
  try {
    all = await posts;
  } catch {
    status.textContent = "Search could not load. Reload the page to try again.";
    return;
  }
  const inTitle = (p) => words.every((w) => p.title.toLowerCase().includes(w));
  const found = words.length
    ? all.filter((p) => words.every((w) => `${p.title} ${p.text}`.toLowerCase().includes(w)))
    : [];
  found.sort((a, b) => inTitle(b) - inTitle(a));
  status.textContent = words.length ? `${found.length} ${found.length === 1 ? "post" : "posts"}` : "";
  results.replaceChildren(
    ...found.map((p) => {
      const li = document.createElement("li");
      const a = document.createElement("a");
      a.href = new URL(p.path.slice(1), site);
      a.textContent = p.title;
      li.append(a, ` ${p.description}`);
      return li;
    }),
  );
}

input.value = new URLSearchParams(location.search).get("q") ?? "";
input.addEventListener("input", search);
input.form.addEventListener("submit", (e) => e.preventDefault());
search();
