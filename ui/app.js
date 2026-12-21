const feedElement = document.querySelector("#feed");
const statusElement = document.querySelector("#status");
const countElement = document.querySelector("#count");
const nextButton = document.querySelector("#next-button");
const syncButton = document.querySelector("#sync-button");
const connectButton = document.querySelector("#connect-button");
const calendarButton = document.querySelector("#calendar-button");
const connectionElement = document.querySelector("#connection");
const calendarSection = document.querySelector("#calendar-section");
const calendarElement = document.querySelector("#calendar");
const actionsSection = document.querySelector("#actions-section");
const actionsElement = document.querySelector("#actions");
const actionsCountElement = document.querySelector("#actions-count");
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

async function proposeAction(payload) {
  const response = await fetch("/actions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    const error = await response.json();
    throw new Error(error.detail || "Could not propose action.");
  }
  await refreshApprovalQueue();
}

function appendLabelledInput(parent, labelText, type, placeholder) {
  const label = document.createElement("label");
  label.textContent = labelText;
  const input = document.createElement("input");
  input.type = type;
  input.placeholder = placeholder;
  label.append(input);
  parent.append(label);
  return input;
}

function addActionForms(dialog, card) {
  const draftHeading = document.createElement("h4");
  draftHeading.textContent = "Propose a reply draft";
  const draftBody = document.createElement("textarea");
  draftBody.placeholder = "Write a draft reply. It will not be sent.";
  const draftButton = document.createElement("button");
  draftButton.className = "secondary";
  draftButton.textContent = "Add draft to approval queue";
  dialog.append(draftHeading, draftBody, draftButton);

  const eventHeading = document.createElement("h4");
  eventHeading.textContent = "Propose a calendar event";
  dialog.append(eventHeading);
  const eventTitle = appendLabelledInput(dialog, "Event title", "text", "Project discussion");
  const eventStart = appendLabelledInput(dialog, "Start", "datetime-local", "");
  const eventEnd = appendLabelledInput(dialog, "End", "datetime-local", "");
  const eventAttendees = appendLabelledInput(
    dialog,
    "Attendees (comma-separated, optional)",
    "text",
    "name@example.com",
  );
  const eventButton = document.createElement("button");
  eventButton.className = "secondary";
  eventButton.textContent = "Add event to approval queue";
  const formError = document.createElement("p");
  formError.className = "form-error";
  formError.setAttribute("role", "alert");
  dialog.append(eventButton, formError);

  draftButton.addEventListener("click", async () => {
    try {
      await proposeAction({
        type: "draft_reply",
        message_id: card.message_id,
        body: draftBody.value,
      });
      statusElement.textContent = "Draft proposal added. Review it in the approval queue.";
      dialog.close();
    } catch (error) {
      formError.textContent = error.message;
    }
  });

  eventButton.addEventListener("click", async () => {
    try {
      if (!eventStart.value || !eventEnd.value) {
        throw new Error("Choose both a start and end time.");
      }
      await proposeAction({
        type: "calendar_event",
        title: eventTitle.value,
        start: new Date(eventStart.value).toISOString(),
        end: new Date(eventEnd.value).toISOString(),
        attendees: eventAttendees.value
          .split(",")
          .map((attendee) => attendee.trim())
          .filter(Boolean),
      });
      statusElement.textContent = "Calendar proposal added. Review its details in the approval queue.";
      dialog.close();
    } catch (error) {
      formError.textContent = error.message;
    }
  });
}

async function refreshApprovalQueue() {
  const [proposedResponse, approvedResponse] = await Promise.all([
    fetch("/actions?status=proposed"),
    fetch("/actions?status=approved"),
  ]);
  if (!proposedResponse.ok || !approvedResponse.ok) {
    throw new Error("Could not load approval queue.");
  }
  const [proposed, approved] = await Promise.all([
    proposedResponse.json(),
    approvedResponse.json(),
  ]);
  const actions = [...proposed.actions, ...approved.actions];
  actionsElement.replaceChildren();
  actionsSection.hidden = actions.length === 0;
  actionsCountElement.textContent = `${actions.length} awaiting action`;
  for (const action of actions) {
    const row = document.createElement("article");
    row.className = "item action-row";
    const details = document.createElement("div");
    const title = document.createElement("strong");
    title.className = "item-title";
    title.textContent = action.type === "draft_reply"
      ? "Create Gmail draft reply"
      : `Create calendar event: ${action.payload.title}`;
    const reason = document.createElement("p");
    reason.className = "reason";
    reason.textContent = action.type === "draft_reply"
      ? `To: ${action.payload.to} · Subject: ${action.payload.subject} · Risk: ${action.risk}\n${action.payload.body}`
      : `When: ${new Date(action.payload.start).toLocaleString()} – ${new Date(action.payload.end).toLocaleString()}\nRisk: ${action.risk}${action.payload.attendees.length ? ` · Attendees: ${action.payload.attendees.join(", ")}` : ""}`;
    details.append(title, reason);
    const controls = document.createElement("div");
    controls.className = "action-controls";
    if (action.status === "proposed") {
      const approve = document.createElement("button");
      approve.className = "primary";
      approve.textContent = "Approve & create";
      approve.dataset.approve = action.id;
      const reject = document.createElement("button");
      reject.className = "secondary";
      reject.textContent = "Reject";
      reject.dataset.reject = action.id;
      controls.append(approve, reject);
    } else {
      const execute = document.createElement("button");
      execute.className = "primary";
      execute.textContent = "Execute approved";
      execute.dataset.execute = action.id;
      controls.append(execute);
    }
    row.append(details, controls);
    actionsElement.append(row);
  }
}

syncButton.addEventListener("click", async () => {
  syncButton.disabled = true;
  statusElement.textContent = "Syncing Gmail and ranking messages…";
  try {
    const response = await fetch("/sync", { method: "POST" });
    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.detail || "Gmail sync failed.");
    }
    const result = await response.json();
    shownCount = 0;
    await loadPage(0, false);
    await refreshApprovalQueue();
    statusElement.textContent = `Synced ${result.imported} changed message(s); ${result.ranked} ranked and ${result.blocked} hostile message(s) excluded.`;
  } catch (error) {
    statusElement.textContent = error.message;
  } finally {
    syncButton.disabled = false;
  }
});

connectButton.addEventListener("click", () => {
  window.location.assign("/auth/google/start");
});

calendarButton.addEventListener("click", async () => {
  calendarButton.disabled = true;
  statusElement.textContent = "Loading calendar events…";
  try {
    const response = await fetch("/calendar/events");
    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.detail || "Calendar request failed.");
    }
    const result = await response.json();
    calendarElement.replaceChildren();
    for (const event of result.events) {
      const row = document.createElement("article");
      row.className = "item";
      const date = document.createElement("span");
      date.className = "rank";
      date.textContent = new Date(event.start).toLocaleDateString();
      const details = document.createElement("div");
      const title = document.createElement("strong");
      title.className = "item-title";
      title.textContent = event.summary;
      const time = document.createElement("p");
      time.className = "reason";
      time.textContent = `${event.all_day ? "All day" : `${new Date(event.start).toLocaleTimeString()} – ${new Date(event.end).toLocaleTimeString()}`}${event.attendees.length ? ` · ${event.attendees.length} attendee(s)` : ""}`;
      details.append(title, time);
      row.append(date, details);
      calendarElement.append(row);
    }
    if (!result.events.length) {
      const empty = document.createElement("div");
      empty.className = "empty";
      empty.textContent = "No upcoming events in the next 30 days.";
      calendarElement.append(empty);
    }
    calendarSection.hidden = false;
    statusElement.textContent = `Loaded ${result.events.length} calendar event(s).`;
  } catch (error) {
    statusElement.textContent = error.message;
  } finally {
    calendarButton.disabled = false;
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

actionsElement.addEventListener("click", async (event) => {
  const button = event.target.closest("[data-approve], [data-reject], [data-execute]");
  if (!button) return;
  button.disabled = true;
  try {
    if (button.dataset.approve) {
      const approvalResponse = await fetch(`/actions/${button.dataset.approve}/approve`, {
        method: "POST",
      });
      if (!approvalResponse.ok) {
        const error = await approvalResponse.json();
        throw new Error(error.detail || "Could not approve action.");
      }
      const executeResponse = await fetch(`/actions/${button.dataset.approve}/execute`, {
        method: "POST",
      });
      if (!executeResponse.ok) {
        const error = await executeResponse.json();
        throw new Error(error.detail || "Action was approved but could not be created.");
      }
      const executed = await executeResponse.json();
      statusElement.textContent = executed.type === "draft_reply"
        ? `Draft created in Gmail (${executed.result.draft_id}). It has not been sent.`
        : `Calendar event created (${executed.result.event_id}).`;
    } else if (button.dataset.execute) {
      const response = await fetch(`/actions/${button.dataset.execute}/execute`, {
        method: "POST",
      });
      if (!response.ok) {
        const error = await response.json();
        throw new Error(error.detail || "Could not execute approved action.");
      }
      statusElement.textContent = "Approved action executed.";
    } else {
      const response = await fetch(`/actions/${button.dataset.reject}/reject`, {
        method: "POST",
      });
      if (!response.ok) {
        const error = await response.json();
        throw new Error(error.detail || "Could not reject action.");
      }
      statusElement.textContent = "Action rejected.";
    }
    await refreshApprovalQueue();
  } catch (error) {
    statusElement.textContent = error.message;
    await refreshApprovalQueue();
  }
});

async function updateGoogleConnection() {
  try {
    const response = await fetch("/auth/status");
    if (!response.ok) throw new Error("Could not check Google connection.");
    const state = await response.json();
    if (!state.google_oauth_configured) {
      connectionElement.textContent = "Google OAuth setup required";
      connectButton.disabled = true;
      statusElement.textContent = "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env to enable Google OAuth.";
      return;
    }
    if (state.authenticated) {
      connectionElement.textContent = state.connected_email || "Google connected";
      connectButton.textContent = "Reconnect Google";
      syncButton.disabled = false;
      calendarButton.disabled = false;
      if (state.missing_scopes.length) {
        connectionElement.textContent = "Reconnect to grant requested permissions";
        statusElement.textContent = "Reconnect Google to grant Gmail draft and Calendar event permissions.";
      } else {
        statusElement.textContent = "Google connected. Sync your inbox or load calendar events.";
      }
      await refreshApprovalQueue();
    } else {
      connectionElement.textContent = "Google not connected";
      connectButton.disabled = false;
      statusElement.textContent = "Connect a Google account to continue.";
    }
  } catch (error) {
    connectionElement.textContent = "Connection status unavailable";
    statusElement.textContent = error.message;
  }
}

updateGoogleConnection();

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

    const briefButton = document.createElement("button");
    briefButton.className = "secondary";
    briefButton.textContent = "Generate local Ollama brief";
    const briefOutput = document.createElement("div");
    briefOutput.setAttribute("aria-live", "polite");
    briefButton.addEventListener("click", async () => {
      briefButton.disabled = true;
      briefButton.textContent = "Analyzing with local Ollama…";
      try {
        const briefResponse = await fetch(
          `/cards/${encodeURIComponent(card.message_id)}/brief`,
        );
        if (!briefResponse.ok) {
          const error = await briefResponse.json();
          throw new Error(error.detail || "Ollama brief could not be generated.");
        }
        const brief = await briefResponse.json();
        briefOutput.replaceChildren();
        const briefText = document.createElement("p");
        briefText.textContent = brief.summary;
        const replyNeeded = document.createElement("p");
        replyNeeded.textContent = `Reply needed: ${brief.reply_needed ? "yes" : "no"}`;
        briefOutput.append(briefText, replyNeeded);
        for (const [headingText, values] of [
          ["Action items", brief.action_items],
          ["Dates", brief.due_dates],
        ]) {
          if (!values.length) continue;
          const heading = document.createElement("strong");
          heading.textContent = headingText;
          const list = document.createElement("ul");
          for (const value of values) {
            const item = document.createElement("li");
            item.textContent = value;
            list.append(item);
          }
          briefOutput.append(heading, list);
        }
        const citations = document.createElement("div");
        citations.className = "citation";
        citations.textContent = brief.citations
          .map((item) => `“${item.quote}”`)
          .join(" · ");
        briefOutput.append(citations);
      } catch (error) {
        briefOutput.textContent = error.message;
      } finally {
        briefButton.disabled = false;
        briefButton.textContent = "Generate local Ollama brief";
      }
    });
    dialog.append(briefButton, briefOutput);
    addActionForms(dialog, card);
    closeButton.addEventListener("click", () => dialog.close());
    dialog.addEventListener("close", () => dialog.remove());
    document.body.append(dialog);
    dialog.showModal();
  } catch (error) {
    statusElement.textContent = error.message;
  }
});
