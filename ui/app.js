const feedElement = document.querySelector("#feed");
const statusElement = document.querySelector("#status");
const countElement = document.querySelector("#count");
const nextButton = document.querySelector("#next-button");
const syncButton = document.querySelector("#sync-button");
let nextCursor = null;
let shownCount = 0;

function renderItems(items, append) {
  if (!append) feedElement.replaceChildren();
  for (const item of items) {
    const row = document.createElement("article");
    row.className = "item";
    const rank = document.createElement("span");
    rank.className = "rank";
    rank.textContent = String(item.rank).padStart(2, "0");

    const content = document.createElement("div");
    const title = document.createElement("a");
    title.className = "item-title";
    title.href = "#";
    title.dataset.message = item.message_id;
    title.textContent = item.title;
    const reason = document.createElement("p");
    reason.className = "reason";
    reason.textContent = item.reason;
    content.append(title, reason);

    const score = document.createElement("span");
    score.className = "score";
    score.textContent = `${Math.round(item.score * 100)}%`;
    row.append(rank, content, score);
    feedElement.append(row);
  }
  shownCount += items.length;
  countElement.textContent = `${shownCount} ${shownCount === 1 ? "item" : "items"}`;
  nextButton.hidden = nextCursor === null;
}

async function loadPage(cursor, append) {
  const response = await fetch(`/feed?cursor=${cursor}`);
  if (!response.ok) throw new Error("Could not load ranked feed.");
  const page = await response.json();
  nextCursor = page.next_cursor;
  renderItems(page.items, append);
}

syncButton.addEventListener("click", async () => {
  syncButton.disabled = true;
  statusElement.textContent = "Ranking synthetic messages…";
  try {
    const response = await fetch("/sync", { method: "POST" });
    if (!response.ok) throw new Error("Demo sync failed. Check that the server is running.");
    const result = await response.json();
    shownCount = 0;
    await loadPage(0, false);
    statusElement.textContent = `Ranked ${result.ranked} synthetic messages. ${result.blocked} hostile message(s) excluded.`;
  } catch (error) {
    statusElement.textContent = error.message;
  } finally {
    syncButton.disabled = false;
  }
});

nextButton.addEventListener("click", async () => {
  if (nextCursor === null) return;
  nextButton.disabled = true;
  try {
    await loadPage(nextCursor, true);
  } catch (error) {
    statusElement.textContent = error.message;
  } finally {
    nextButton.disabled = false;
  }
});

feedElement.addEventListener("click", async (event) => {
  const link = event.target.closest("[data-message]");
  if (!link) return;
  event.preventDefault();
  try {
    const response = await fetch(`/cards/${encodeURIComponent(link.dataset.message)}`);
    if (!response.ok) throw new Error("Evidence could not be loaded.");
    const card = await response.json();
    const dialog = document.createElement("dialog");
    const closeButton = document.createElement("button");
    closeButton.className = "close";
    closeButton.setAttribute("aria-label", "Close");
    closeButton.textContent = "×";
    const label = document.createElement("p");
    label.className = "eyebrow";
    label.textContent = `SOURCE EMAIL · ${card.message_id}`;
    const heading = document.createElement("h3");
    heading.textContent = card.title;
    const summary = document.createElement("p");
    summary.textContent = card.summary;
    const citation = document.createElement("div");
    citation.className = "citation";
    citation.textContent = `Cited evidence · message ${card.citations[0].source_id}`;
    dialog.append(closeButton, label, heading, summary, citation);
    closeButton.addEventListener("click", () => dialog.close());
    dialog.addEventListener("close", () => dialog.remove());
    document.body.append(dialog);
    dialog.showModal();
  } catch (error) {
    statusElement.textContent = error.message;
  }
});
