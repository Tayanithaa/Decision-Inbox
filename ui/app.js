const feedElement = document.querySelector("#feed");
const statusElement = document.querySelector("#status");
const countElement = document.querySelector("#count");
const dateFilterStatus = document.querySelector("#date-filter-status");
const clearDateFilterButton = document.querySelector("#clear-date-filter");
const dateFilterForm = document.querySelector("#date-filter-form");
const receivedDateInput = document.querySelector("#received-date");
const nextButton = document.querySelector("#next-button");
const syncButton = document.querySelector("#sync-button");
const connectButton = document.querySelector("#connect-button");
const calendarButton = document.querySelector("#calendar-button");
const composeButton = document.querySelector("#compose-button");
const eventProposalButton = document.querySelector("#event-proposal-button");
const connectionElement = document.querySelector("#connection");
const calendarSection = document.querySelector("#calendar-section");
const calendarElement = document.querySelector("#calendar");
const actionsSection = document.querySelector("#actions-section");
const actionsElement = document.querySelector("#actions");
const actionsCountElement = document.querySelector("#actions-count");
let canWriteGoogle = false;
let nextCursor = null;
let shownCount = 0;
let selectedReceivedOn = null;
let selectedTimezoneOffset = 0;

function localDateKey(value) {
  const date = new Date(value);
  return [
    date.getFullYear(),
    String(date.getMonth() + 1).padStart(2, "0"),
    String(date.getDate()).padStart(2, "0"),
  ].join("-");
}

function formatDateKey(value) {
  const [year, month, day] = value.split("-").map(Number);
  return new Date(year, month - 1, day).toLocaleDateString();
}

function updateDateFilterStatus() {
  const active = selectedReceivedOn !== null;
  dateFilterStatus.hidden = !active;
  clearDateFilterButton.hidden = !active;
  dateFilterStatus.textContent = active
    ? `Received ${formatDateKey(selectedReceivedOn)}`
    : "";
}

async function applyReceivedDate(dateKey, timezoneOffset) {
  selectedReceivedOn = dateKey;
  selectedTimezoneOffset = timezoneOffset;
  shownCount = 0;
  try {
    await loadPage(0, false);
    statusElement.textContent =
      `Showing inbox mail received on ${formatDateKey(selectedReceivedOn)}.`;
  } catch (error) {
    statusElement.textContent = error.message;
  }
}

function renderItems(items, append) {
  if (!append) feedElement.replaceChildren();
  if (!append && items.length === 0) {
    const empty = document.createElement("div");
    empty.className = "empty";
    empty.textContent = selectedReceivedOn
      ? `No inbox mail received on ${formatDateKey(selectedReceivedOn)}.`
      : "No inbox mail to show. Sync Gmail to refresh your inbox.";
    feedElement.append(empty);
  }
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
    const openMessage = document.createElement("button");
    openMessage.className = "open-message";
    openMessage.dataset.message = item.message_id;
    openMessage.textContent = "Open full email →";
    const receivedAt = new Date(item.received_at);
    const dateButton = document.createElement("button");
    dateButton.className = "mail-date";
    dateButton.dataset.receivedOn = localDateKey(item.received_at);
    dateButton.dataset.timezoneOffset = String(receivedAt.getTimezoneOffset());
    dateButton.textContent = receivedAt.toLocaleDateString();
    dateButton.title = `Show inbox mail received on ${dateButton.textContent}`;
    dateButton.setAttribute(
      "aria-label",
      `Show mail received on ${dateButton.textContent}`,
    );
    const reason = document.createElement("p");
    reason.className = "reason";
    reason.textContent = item.reason;
    content.append(title, dateButton, openMessage, reason);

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
  const params = new URLSearchParams({ cursor: String(cursor) });
  if (selectedReceivedOn) {
    params.set("received_on", selectedReceivedOn);
    params.set("timezone_offset_minutes", String(selectedTimezoneOffset));
  }
  const response = await fetch(`/feed?${params}`);
  if (!response.ok) throw new Error("Could not load ranked feed.");
  const page = await response.json();
  nextCursor = page.next_cursor;
  renderItems(page.items, append);
  updateDateFilterStatus();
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

function createDialog(titleText, descriptionText) {
  const dialog = document.createElement("dialog");
  const closeButton = document.createElement("button");
  closeButton.className = "close";
  closeButton.setAttribute("aria-label", "Close");
  closeButton.textContent = "×";
  const heading = document.createElement("h3");
  heading.textContent = titleText;
  const description = document.createElement("p");
  description.className = "reason";
  description.textContent = descriptionText;
  dialog.append(closeButton, heading, description);
  closeButton.addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
  return dialog;
}

function openComposeDialog() {
  const dialog = createDialog(
    "Write a new email",
    "This will be saved as a Gmail draft after you review and approve it. It will not be sent.",
  );
  const to = appendLabelledInput(dialog, "To", "email", "person@example.com");
  const subject = appendLabelledInput(dialog, "Subject", "text", "Email subject");
  const bodyLabel = document.createElement("label");
  bodyLabel.textContent = "Message";
  const body = document.createElement("textarea");
  body.placeholder = "Write your email…";
  bodyLabel.append(body);
  dialog.append(bodyLabel);
  const error = document.createElement("p");
  error.className = "form-error";
  error.setAttribute("role", "alert");
  const queueButton = document.createElement("button");
  queueButton.className = "primary";
  queueButton.textContent = "Review draft";
  dialog.append(error, queueButton);
  queueButton.addEventListener("click", async () => {
    error.textContent = "";
    if (!to.value.trim() || !subject.value.trim() || !body.value.trim()) {
      error.textContent = "Enter a recipient, subject, and message.";
      return;
    }
    queueButton.disabled = true;
    try {
      await proposeAction({
        type: "email_draft",
        to: to.value.trim(),
        subject: subject.value.trim(),
        body: body.value,
      });
      statusElement.textContent = "Email draft is in the approval queue; nothing has been sent.";
      dialog.close();
    } catch (requestError) {
      error.textContent = requestError.message;
    } finally {
      queueButton.disabled = false;
    }
  });
}

function openEventDialog() {
  const dialog = createDialog(
    "Plan a calendar event",
    "Review the event details in the approval queue before it is added to Google Calendar. Invitations are not sent.",
  );
  const title = appendLabelledInput(dialog, "Event title", "text", "Project discussion");
  const start = appendLabelledInput(dialog, "Start", "datetime-local", "");
  const end = appendLabelledInput(dialog, "End", "datetime-local", "");
  const attendees = appendLabelledInput(
    dialog,
    "Attendees (comma-separated, optional)",
    "text",
    "person@example.com",
  );
  const error = document.createElement("p");
  error.className = "form-error";
  error.setAttribute("role", "alert");
  const queueButton = document.createElement("button");
  queueButton.className = "primary";
  queueButton.textContent = "Review event";
  dialog.append(error, queueButton);
  queueButton.addEventListener("click", async () => {
    error.textContent = "";
    if (!title.value.trim() || !start.value || !end.value) {
      error.textContent = "Enter a title and choose both start and end times.";
      return;
    }
    queueButton.disabled = true;
    try {
      await proposeAction({
        type: "calendar_event",
        title: title.value.trim(),
        start: new Date(start.value).toISOString(),
        end: new Date(end.value).toISOString(),
        attendees: attendees.value
          .split(",")
          .map((attendee) => attendee.trim())
          .filter(Boolean),
      });
      statusElement.textContent = "Calendar event is in the approval queue.";
      dialog.close();
    } catch (requestError) {
      error.textContent = requestError.message;
    } finally {
      queueButton.disabled = false;
    }
  });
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

  const formError = document.createElement("p");
  formError.className = "form-error";
  formError.setAttribute("role", "alert");
  dialog.append(formError);

  draftButton.addEventListener("click", async () => {
    try {
      await proposeAction({
        type: "draft_reply",
        message_id: card.message_id,
        body: draftBody.value,
      });
      statusElement.textContent = "Reply draft is in the approval queue; nothing has been sent.";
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
  actionsCountElement.textContent = `${actions.length} awaiting action`;
  if (!actions.length) {
    const empty = document.createElement("div");
    empty.className = "empty";
    empty.textContent = "Drafts and calendar events you propose will appear here for approval.";
    actionsElement.append(empty);
    return;
  }
  for (const action of actions) {
    const row = document.createElement("article");
    row.className = "item action-row";
    const details = document.createElement("div");
    const title = document.createElement("strong");
    title.className = "item-title";
    title.textContent = action.type === "draft_reply"
      ? "Create Gmail draft reply"
      : action.type === "email_draft"
        ? "Create new Gmail draft"
        : `Create calendar event: ${action.payload.title}`;
    const reason = document.createElement("p");
    reason.className = "reason";
    reason.textContent = action.type === "draft_reply" || action.type === "email_draft"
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

clearDateFilterButton.addEventListener("click", async () => {
  selectedReceivedOn = null;
  selectedTimezoneOffset = 0;
  receivedDateInput.value = "";
  shownCount = 0;
  try {
    await loadPage(0, false);
    statusElement.textContent = "Showing all inbox dates.";
  } catch (error) {
    statusElement.textContent = error.message;
  }
});

dateFilterForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!receivedDateInput.value) {
    statusElement.textContent = "Choose a date to filter the inbox.";
    return;
  }
  const [year, month, day] = receivedDateInput.value.split("-").map(Number);
  const localDate = new Date(year, month - 1, day, 12);
  await applyReceivedDate(
    receivedDateInput.value,
    localDate.getTimezoneOffset(),
  );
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
      statusElement.textContent = executed.type !== "calendar_event"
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
      canWriteGoogle = state.missing_scopes.length === 0;
      composeButton.disabled = !canWriteGoogle;
      eventProposalButton.disabled = !canWriteGoogle;
      composeButton.title = canWriteGoogle
        ? "Prepare a Gmail draft for approval"
        : "Reconnect Google and grant Gmail draft and Calendar event permissions";
      eventProposalButton.title = composeButton.title;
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
      canWriteGoogle = false;
      composeButton.disabled = true;
      eventProposalButton.disabled = true;
      statusElement.textContent = "Connect a Google account to continue.";
    }
  } catch (error) {
    connectionElement.textContent = "Connection status unavailable";
    statusElement.textContent = error.message;
  }
}

composeButton.addEventListener("click", () => {
  if (canWriteGoogle) openComposeDialog();
});

eventProposalButton.addEventListener("click", () => {
  if (canWriteGoogle) openEventDialog();
});

updateGoogleConnection();

feedElement.addEventListener("click", async (event) => {
  const dateButton = event.target.closest("[data-received-on]");
  if (dateButton) {
    event.preventDefault();
    receivedDateInput.value = dateButton.dataset.receivedOn;
    await applyReceivedDate(
      dateButton.dataset.receivedOn,
      Number(dateButton.dataset.timezoneOffset),
    );
    return;
  }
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
    label.textContent = `FULL EMAIL · ${card.message_id}`;
    const heading = document.createElement("h3");
    heading.textContent = card.title;
    const metadata = document.createElement("div");
    metadata.className = "email-metadata";
    const sender = document.createElement("p");
    sender.textContent = `From: ${card.sender}`;
    const recipients = document.createElement("p");
    recipients.textContent = `To: ${card.recipients.join(", ") || "Not specified"}`;
    const received = document.createElement("p");
    received.textContent = `Received: ${new Date(card.received_at).toLocaleString()}`;
    metadata.append(sender, recipients, received);
    const summary = document.createElement("p");
    summary.className = "email-body";
    summary.textContent = card.summary;
    const citation = document.createElement("div");
    citation.className = "citation";
    citation.textContent = `Cited evidence · message ${card.citations[0].source_id}`;
    dialog.append(closeButton, label, heading, metadata, summary, citation);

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

    const workflowHeading = document.createElement("h4");
    workflowHeading.textContent = "Multi-agent decision workflow";
    const workflowDescription = document.createElement("p");
    workflowDescription.className = "reason";
    workflowDescription.textContent =
      "Guardian → Triage → Thread context → Decision → Action recommendation. This workflow does not create drafts or calendar events.";
    const workflowButton = document.createElement("button");
    workflowButton.className = "secondary";
    workflowButton.textContent = "Run agent workflow";
    const workflowOutput = document.createElement("div");
    workflowOutput.setAttribute("aria-live", "polite");
    dialog.append(
      workflowHeading,
      workflowDescription,
      workflowButton,
      workflowOutput,
    );
    workflowButton.addEventListener("click", async () => {
      workflowButton.disabled = true;
      workflowButton.textContent = "Agents are analyzing…";
      workflowOutput.replaceChildren();
      try {
        const workflowResponse = await fetch(
          `/cards/${encodeURIComponent(card.message_id)}/workflow`,
          { method: "POST" },
        );
        if (!workflowResponse.ok) {
          const error = await workflowResponse.json();
          throw new Error(error.detail || "Agent workflow could not be completed.");
        }
        const result = await workflowResponse.json();
        const stageList = document.createElement("p");
        stageList.className = "citation";
        stageList.textContent = result.stages
          .map((stage) => `${stage.name}: ${stage.status}`)
          .join(" · ");
        workflowOutput.append(stageList);
        if (result.guardian.verdict === "blocked") {
          const blocked = document.createElement("p");
          blocked.className = "form-error";
          blocked.textContent = "Guardian blocked this analysis. No action was recommended.";
          workflowOutput.append(blocked);
          return;
        }
        if (result.triage) {
          const triage = document.createElement("p");
          triage.textContent =
            `Triage · ${result.triage.priority} priority · ` +
            `${result.triage.reply_needed ? "reply likely needed" : "no reply identified"}: ` +
            result.triage.summary;
          workflowOutput.append(triage);
          for (const [headingText, values] of [
            ["Triage action items", result.triage.action_items],
            ["Triage dates", result.triage.due_dates],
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
            workflowOutput.append(heading, list);
          }
        }
        if (result.decision) {
          const recommendation = document.createElement("p");
          recommendation.textContent =
            `Decision · ${result.decision.recommendation} ` +
            `(confidence ${Math.round(result.decision.confidence * 100)}%)`;
          workflowOutput.append(recommendation);
          if (result.decision.options.length) {
            const options = document.createElement("ul");
            for (const value of result.decision.options) {
              const item = document.createElement("li");
              item.textContent = value;
              options.append(item);
            }
            workflowOutput.append(options);
          }
          const evidence = document.createElement("div");
          evidence.className = "citation";
          evidence.textContent = result.decision.citations
            .map((item) => `${item.source_id}: “${item.quote}”`)
            .join(" · ");
          workflowOutput.append(evidence);
        }
        const actionRecommendation = document.createElement("p");
        actionRecommendation.textContent =
          `Action agent · ${result.action.type}: ${result.action.rationale} ` +
          (result.action.approval_required ? "User approval is required." : "");
        workflowOutput.append(actionRecommendation);
      } catch (error) {
        workflowOutput.textContent = error.message;
      } finally {
        workflowButton.disabled = false;
        workflowButton.textContent = "Run agent workflow";
      }
    });
    addActionForms(dialog, card);
    closeButton.addEventListener("click", () => dialog.close());
    dialog.addEventListener("close", () => dialog.remove());
    document.body.append(dialog);
    dialog.showModal();
  } catch (error) {
    statusElement.textContent = error.message;
  }
});
