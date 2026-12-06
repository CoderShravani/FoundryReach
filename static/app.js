const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

let matchCache = [];
let activeStartup = null;
let activeFounder = null;
let activeFounderContacts = [];
let searchTimer = null;

// --------------------------------------------------
// API AND GENERAL UTILITIES
// --------------------------------------------------

async function api(path, options = {}) {
  const headers = {
    ...(options.body instanceof FormData
      ? {}
      : { "Content-Type": "application/json" }),
    ...(options.headers || {}),
  };

  const response = await fetch(path, {
    ...options,
    headers,
  });

  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    throw new Error(data.detail || data.message || "Something went wrong.");
  }

  return data;
}

function toast(message) {
  const el = $("#toast");

  if (!el) {
    console.log(message);
    return;
  }

  el.textContent = message;
  el.classList.add("show");

  setTimeout(() => {
    el.classList.remove("show");
  }, 2600);
}

function initials(name = "") {
  const parts = String(name).trim().split(/\s+/).filter(Boolean);

  if (!parts.length) return "U";

  if (parts.length === 1) {
    return parts[0].slice(0, 1).toUpperCase();
  }

  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

function escapeHtml(value = "") {
  return String(value).replace(
    /[&<>"']/g,
    (char) =>
      ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;",
      })[char],
  );
}

function safeArray(value) {
  return Array.isArray(value) ? value : [];
}

// --------------------------------------------------
// FOUNDER CONTACT HELPERS
// --------------------------------------------------

function contactVerificationLabel(contact = {}) {
  const status = String(
    contact.verification_status ||
    (contact.verified === true ? "publicly_listed" : "") ||
    (contact.verified === false ? "unverified" : "")
  ).trim();

  if (status === "deliverability_checked") return "Deliverability checked";
  if (status === "publicly_listed") return "Publicly listed / verified";
  if (status === "unverified") return "Not verified";
  if (status) return status.replaceAll("_", " ");

  return "Verification status not provided";
}

function usableFounderContacts(contacts) {
  return safeArray(contacts)
    .filter((contact) =>
      contact &&
      typeof contact.email === "string" &&
      contact.email.trim() !== ""
    )
    .map((contact) => ({
      ...contact,
      email: contact.email.trim(),
      source_url: contact.source_url || contact.source || "",
      source_label: contact.source_label || "View source",
      email_type: contact.email_type || contact.type || "Contact address",
    }));
}

function founderContactsMarkup(contacts) {
  const availableContacts = usableFounderContacts(contacts);

  if (!availableContacts.length) {
    return `
      <p class="contact-empty">
        No public email address is recorded for this founder.
        FoundryReach will not guess an email address.
      </p>
    `;
  }

  return availableContacts.map((contact) => {
    const email = contact.email;
    const emailType = contact.email_type;
    const status = contactVerificationLabel(contact);
    const sourceUrl = String(contact.source_url || "").trim();
    const sourceLabel = contact.source_label || "View source";
    const notes = contact.notes || "";

    return `
      <div class="founder-contact">
        <div class="founder-contact-main">
          <b><a href="mailto:${escapeHtml(email)}">${escapeHtml(email)}</a></b>
          <span>${escapeHtml(emailType)}</span>
          <small>${escapeHtml(status)}</small>
          ${notes ? `<small>${escapeHtml(notes)}</small>` : ""}
          ${
            sourceUrl
              ? `<a href="${escapeHtml(sourceUrl)}" target="_blank" rel="noreferrer">${escapeHtml(sourceLabel)} ↗</a>`
              : `<small>Source URL not supplied</small>`
          }
        </div>
      </div>
    `;
  }).join("");
}

function showError(container, message) {
  if (!container) return;

  container.innerHTML = `
    <div class="empty-state">
      ${escapeHtml(message)}
    </div>
  `;
}

// --------------------------------------------------
// DYNAMIC SIDEBAR IDENTITY
// --------------------------------------------------

function updateSidebarIdentity(name = "") {
  const cleanName = String(name || "").trim();

  const avatar = $("#sidebar-avatar");
  const nameElement = $("#sidebar-name");
  const subtitle = $("#sidebar-subtitle");

  if (!avatar || !nameElement || !subtitle) return;

  if (!cleanName) {
    avatar.textContent = "U";
    nameElement.textContent = "Your workspace";
    subtitle.textContent = "Profile not set up";
    return;
  }

  avatar.textContent = initials(cleanName);
  nameElement.textContent = cleanName;
  subtitle.textContent = "Personal workspace";
}

// Update sidebar immediately as the user types.

const profileNameInput = $("#profile-form")?.elements.namedItem("name");

if (profileNameInput) {
  profileNameInput.addEventListener("input", () => {
    updateSidebarIdentity(profileNameInput.value);
  });
}

// --------------------------------------------------
// PROFILE STATE
// --------------------------------------------------

function isProfileReady(dashboard) {
  return Boolean(dashboard?.profile_ready);
}

function profileSignalCount(profile = {}) {
  return safeArray(profile.skills).length + safeArray(profile.interests).length;
}

function showEmptyProfileMessage(container, message) {
  if (!container) return;

  container.innerHTML = `
    <div class="empty-state">
      <h3>Your founder discovery starts with your profile.</h3>

      <p>
        ${escapeHtml(message)}
      </p>

      <button
        type="button"
        class="primary-btn"
        data-go="profile"
      >
        Complete my profile →
      </button>
    </div>
  `;

  $$("[data-go]", container).forEach((button) => {
    button.addEventListener("click", () => {
      showView(button.dataset.go);
    });
  });
}

// --------------------------------------------------
// NAVIGATION
// --------------------------------------------------

function showView(view) {
  $$(".view").forEach((el) => {
    el.classList.remove("active-view");
  });

  const target = $(`#${view}-view`);

  if (!target) return;

  target.classList.add("active-view");

  $$(".nav-item").forEach((el) => {
    el.classList.toggle("active", el.dataset.view === view);
  });

  const pageNames = {
    overview: "Overview",
    discover: "Discover founders",
    profile: "My profile",
    outreach: "Outreach tracker",
  };

  const pageName = $("#page-name");

  if (pageName) {
    pageName.textContent = pageNames[view] || view;
  }

  if (view === "discover") loadMatches();
  if (view === "profile") loadProfile();
  if (view === "outreach") loadTracker();

  window.scrollTo({
    top: 0,
    behavior: "smooth",
  });
}

$$('[data-view][role="button"]').forEach((element) => {
  element.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      showView(element.dataset.view);
    }
  });
});

// GLOBAL NAVIGATION — supports static and dynamically created buttons.
document.addEventListener("click", (event) => {
  const navigationElement = event.target.closest("[data-view], [data-go]");

  if (!navigationElement) return;

  const view =
    navigationElement.dataset.view ||
    navigationElement.dataset.go;

  if (view) {
    event.preventDefault();
    showView(view);
  }
});

// --------------------------------------------------
// FOUNDER CARDS
// --------------------------------------------------

function cardMarkup(item) {
  const status = item.outreach?.status || "Not contacted";

  return `
    <article
      class="match-card"
      data-open="${escapeHtml(item.id)}"
    >
      <div class="card-top">

        <div class="company-mark">
          ${initials(item.name)}
        </div>

        <span class="match-score">
          ${Number(item.score) || 0}% match
        </span>

      </div>

      <h3>${escapeHtml(item.name)}</h3>

      <div class="founder-name">
        ${escapeHtml(item.company)}
        ·
        ${escapeHtml(item.role)}
      </div>

      <div class="company-meta">

        <span class="pill">
          ${escapeHtml(item.sector)}
        </span>

        <span class="pill">
          ${escapeHtml(item.city)}
        </span>

      </div>

      <div class="match-reason">
        ${escapeHtml(safeArray(item.reasons)[0] || "Profile alignment")}
      </div>

      <div class="card-bottom">
        <span>${escapeHtml(status)}</span>
        <b>View founder ↗</b>
      </div>
    </article>
  `;
}

function bindOpeners(root = document) {
  $$("[data-open]", root).forEach((el) => {
    el.addEventListener("click", () => {
      openFounder(el.dataset.open);
    });
  });
}

// --------------------------------------------------
// OVERVIEW DASHBOARD
// --------------------------------------------------

async function loadOverview() {
  try {
    const [dashboard, matches] = await Promise.all([
      api("/api/dashboard"),
      api("/api/founders"),
    ]);

    const statuses = dashboard.founder_status_counts || {};

    const drafts =
      (statuses["Draft ready"] || 0) +
      (statuses["Approved"] || 0) +
      (statuses["Opened in Gmail"] || 0);

    const sent =
      (statuses["Sent"] || 0) +
      (statuses["Test sent"] || 0) +
      (statuses["Replied"] || 0) +
      (statuses["Follow-up"] || 0);

    const profile = dashboard.profile || {};

    // Keep sidebar identity synchronised with the saved profile.
    updateSidebarIdentity(profile.name);

    const statsGrid = $("#stats-grid");

    if (statsGrid) {
      statsGrid.innerHTML = `
        <div class="stat-card">
          <span>Founders in your pool</span>
          <strong>${dashboard.founder_count || 0}</strong>
          <small>
            Across ${dashboard.startup_count || 0} Indian startups
          </small>
        </div>

        <div class="stat-card">
          <span>Drafts ready</span>
          <strong>${drafts}</strong>
          <small>Personalised and editable</small>
        </div>

        <div class="stat-card">
          <span>Conversations tracked</span>
          <strong>${sent}</strong>
          <small>Updated by you</small>
        </div>

        <div class="stat-card accent-stat">
          <span>Profile strength</span>
          <strong>${profileSignalCount(profile)} signals</strong>
          <small>Skills and interests used for matching</small>
        </div>
      `;
    }

    const topMatches = $("#top-matches");

    if (!topMatches) return;

    if (!isProfileReady(dashboard)) {
      showEmptyProfileMessage(
        topMatches,
        "Upload your CV or enter your professional details. FoundryReach will use your saved profile to rank relevant founders.",
      );

      return;
    }

    const items = safeArray(matches.items);

    if (!items.length) {
      showError(
        topMatches,
        "Your profile is saved, but no eligible founders were found. Try reviewing your preferences.",
      );

      return;
    }

    topMatches.innerHTML = items.slice(0, 3).map(cardMarkup).join("");

    bindOpeners(topMatches);
  } catch (error) {
    toast(error.message);
  }
}

// --------------------------------------------------
// FOUNDER DISCOVERY
// --------------------------------------------------

async function loadMatches() {
  const searchInput = $("#search-input");
  const sectorFilter = $("#sector-filter");
  const founderList = $("#founder-list");

  if (!founderList) return;

  try {
    const params = new URLSearchParams({
      q: searchInput?.value || "",
      sector: sectorFilter?.value || "All",
    });

    const data = await api(`/api/founders?${params.toString()}`);

    matchCache = safeArray(data.items);

    if (sectorFilter && sectorFilter.options.length === 1) {
      safeArray(data.sectors).forEach((value) => {
        sectorFilter.add(new Option(value, value));
      });
    }

    const resultCount = $("#result-count");

    if (resultCount) {
      resultCount.textContent = `${data.total || 0} individual founders`;
    }

    if (!matchCache.length) {
      const dashboard = await api("/api/dashboard");

      if (!isProfileReady(dashboard)) {
        showEmptyProfileMessage(
          founderList,
          data.message ||
            "Complete your professional profile before discovering founders.",
        );
      } else {
        showError(
          founderList,
          "No founders match your search. Try another name or sector.",
        );
      }

      return;
    }

    founderList.innerHTML = matchCache
      .map(
        (item) => `
      <article
        class="founder-row"
        data-founder="${escapeHtml(item.id)}"
      >

        <div class="company-mark">
          ${initials(item.name)}
        </div>

        <div>

          <h3>${escapeHtml(item.name)}</h3>

          <p>
            ${escapeHtml(item.role)}
            <span>·</span>
            ${escapeHtml(item.company)}
            <span>·</span>
            ${escapeHtml(item.city)}
          </p>

          <div class="reason-line">
            ${escapeHtml(safeArray(item.reasons).join(" / "))}
          </div>

        </div>

        <div class="row-actions">
          <b>${Number(item.score) || 0}%</b>
          <small>relevance</small>
          <button type="button">
            View founder ↗
          </button>
        </div>

      </article>
    `,
      )
      .join("");

    $$("[data-founder]", founderList).forEach((el) => {
      el.addEventListener("click", () => {
        openFounder(el.dataset.founder);
      });
    });
  } catch (error) {
    showError(founderList, error.message);
    toast(error.message);
  }
}

if ($("#search-input")) {
  $("#search-input").addEventListener("input", () => {
    clearTimeout(searchTimer);

    searchTimer = setTimeout(loadMatches, 250);
  });
}

if ($("#sector-filter")) {
  $("#sector-filter").addEventListener("change", loadMatches);
}

// --------------------------------------------------
// FOUNDER DETAILS
// --------------------------------------------------

async function openFounder(id) {
  try {
    activeFounder = id;

    const item = await api(`/api/founders/${encodeURIComponent(id)}`);

    // Keep only contact records that contain an actual email address.
    activeFounderContacts = usableFounderContacts(item.contacts);

    const chips = [
      ...safeArray(item.matched_skills),
      ...safeArray(item.matched_interests),
      ...safeArray(item.matched_roles),
    ];

    const breakdown = Object.entries(item.score_breakdown || {})
      .map(([label, value]) => {
        return `${escapeHtml(label.replaceAll("_", " "))} ${value}`;
      })
      .join(" · ");

    $("#modal-content").innerHTML = `
      <div class="detail-header">

        <div class="company-mark">
          ${initials(item.name)}
        </div>

        <div>
          <h2>${escapeHtml(item.name)}</h2>
          <p>
            ${escapeHtml(item.role)}
            ·
            ${escapeHtml(item.company)}
          </p>
        </div>

        <div class="detail-score">
          ${Number(item.score) || 0}%

          <small style="
            display:block;
            font:500 9px 'DM Sans';
            color:#8793a2;
            text-align:right
          ">
            MATCH
          </small>
        </div>

      </div>

      <div class="detail-block">

        <h4>Why this founder aligns with my profile</h4>

        <p>
          ${escapeHtml(safeArray(item.reasons).join(". "))}.
          This is a directional relevance estimate based on
          the profile I supplied, not a claim of an open role.
        </p>

        <div class="founder-chips">
          ${
            chips.length
              ? chips
                  .map(
                    (term) => `
                  <span class="founder-chip">
                    ${escapeHtml(term)}
                  </span>
                `,
                  )
                  .join("")
              : '<span class="founder-chip">Explore company context</span>'
          }
        </div>

        <p class="score-breakdown">
          Score: ${breakdown}
        </p>

      </div>

      <div class="detail-block">

        <h4>Company and product context</h4>

        <p>${escapeHtml(item.description)}</p>

        <p style="margin-top:8px">

          <span class="pill">
            ${escapeHtml(item.sector)}
          </span>

          <span class="pill">
            ${escapeHtml(item.city)}
          </span>

          <span class="pill">
            ${escapeHtml(item.stage)}
          </span>

        </p>

        <a
          href="${escapeHtml(item.website || "#")}"
          target="_blank"
          rel="noreferrer"
          style="color:#218675"
        >
          Company website ↗
        </a>

      </div>

      <div class="detail-block">

        <h4>Public contact information</h4>

        <p class="contact-disclaimer">
          These are publicly listed contact routes, not necessarily
          the founder's personal inbox. Check the contact type and
          source before using an address.
        </p>

        ${founderContactsMarkup(activeFounderContacts)}

      </div>

      <div class="detail-block">

        <h4>Professional background</h4>

        <p>
          ${escapeHtml(item.professional_background)}
        </p>

        <p style="margin-top:8px">
          ${safeArray(item.experience_context)
            .map((line) => escapeHtml(line))
            .join("<br>")}
        </p>

        <p style="
          font-size:10px;
          color:#8493a0;
          margin-top:8px
        ">
          ${
            item.background_verified
              ? "A public founder profile is available as a starting point; confirm details against the founder’s current profile."
              : "Detailed prior roles and education are not independently verified for this founder. I have not filled those gaps with guesses."
          }
        </p>

        <a
          href="${escapeHtml(item.background_source || item.source || "#")}"
          target="_blank"
          rel="noreferrer"
          style="color:#218675"
        >
          Open background source ↗
        </a>

        ·

        <a
          href="${escapeHtml(item.linkedin_search || "#")}"
          target="_blank"
          rel="noreferrer"
          style="color:#218675"
        >
          Find LinkedIn profile ↗
        </a>

      </div>

      <div class="detail-block">

        <h4>Source and verification</h4>

        <p>
          <a
            href="${escapeHtml(item.source || "#")}"
            target="_blank"
            rel="noreferrer"
            style="color:#218675"
          >
            Open source record ↗
          </a>
        </p>

        <p style="font-size:10px;color:#8490a0">
          ${escapeHtml(item.source_note)}
        </p>

      </div>

      <div class="detail-actions">

        <button class="primary-btn" id="draft-button">
          Suggest a personalised email
          <span>→</span>
        </button>

        <a
          class="secondary-btn"
          href="${escapeHtml(item.website || "#")}"
          target="_blank"
          rel="noreferrer"
        >
          Visit company ↗
        </a>

      </div>
    `;

    $("#modal").classList.remove("hidden");

    $("#draft-button").addEventListener("click", () => createFounderDraft(id));
  } catch (error) {
    toast(error.message);
  }
}

// --------------------------------------------------
// FOUNDER EMAIL DRAFT
// --------------------------------------------------

async function createFounderDraft(id) {
  try {
    const contacts = usableFounderContacts(activeFounderContacts);

    const draft = await api(`/api/founders/${encodeURIComponent(id)}/draft`, {
      method: "POST",
      body: JSON.stringify({}),
    });

    $("#modal-content").innerHTML = `
      <div class="eyebrow">
        PERSONALISED SUGGESTION · REVIEW BEFORE USE
      </div>

      <h2 style="
        font:800 22px Manrope;
        margin:0 0 5px
      ">
        Make it sound like me.
      </h2>

      <p style="
        font-size:10px;
        color:#8490a0;
        margin:0
      ">
        The draft uses my saved profile and the
        founder/company context. I can edit every line.
      </p>

      <div class="draft-fields">

        ${
          contacts.length
            ? `
              <label>
                Available public contact addresses

                <select id="founder-contact-select">
                  ${contacts.map((contact, index) => `
                    <option value="${index}">
                      ${escapeHtml(contact.email || "Email unavailable")}
                      — ${escapeHtml(contact.email_type || "Contact address")}
                      (${escapeHtml(contactVerificationLabel(contact))})
                    </option>
                  `).join("")}
                </select>
              </label>
            `
            : ""
        }

        <label>
          Contact email address

          <input
            id="founder-email"
            type="email"
            inputmode="email"
            autocomplete="email"
            value="${escapeHtml(contacts[0]?.email || "")}"
            placeholder="Enter an email address you have verified"
            required
          >
        </label>

        ${
          contacts.length
            ? `
              <p class="contact-disclaimer">
                The selected address is labelled
                "${escapeHtml(contacts[0]?.email_type || "Contact address")}".
                It may be a general company or investor-relations inbox,
                not a direct founder email. Verify that it is appropriate
                for your purpose before opening Gmail.
              </p>
            `
            : ""
        }

        <label>
          Subject

          <input
            id="draft-subject"
            value="${escapeHtml(draft.subject)}"
          >
        </label>

        <label>
          Email body

          <textarea id="draft-body">${escapeHtml(draft.body)}</textarea>
        </label>

      </div>

      <div class="draft-warning">
        ${
          contacts.length
            ? "A public contact address is available above. It may be a company-level inbox rather than a personal founder address. Check its source and suitability before proceeding."
            : "No public contact address is present in the research dataset, so I won't guess one. Add an address only after checking a reliable public source."
        }

        Approving saves the draft and opens a pre-filled Gmail
        compose window; nothing is sent automatically.
      </div>

      <div class="detail-actions">

        <button class="primary-btn" id="save-draft">
          Approve & open Gmail
          <span>↗</span>
        </button>

        <button class="secondary-btn" id="back-detail">
          Back to founder
        </button>

      </div>
    `;

    // When the dropdown changes, update the email input.
    const contactSelect = $("#founder-contact-select");
    const founderEmailInput = $("#founder-email");

    if (contactSelect && founderEmailInput) {
      contactSelect.addEventListener("change", () => {
        const selectedContact = contacts[Number(contactSelect.value)];

        if (selectedContact?.email) {
          founderEmailInput.value = selectedContact.email;
        }
      });
    }

    $("#save-draft").addEventListener("click", async () => {
      const recipient = $("#founder-email").value.trim();

      if (!recipient || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(recipient)) {
        toast("Enter a valid, verified founder email address first.");

        $("#founder-email").focus();
        return;
      }

      const subject = $("#draft-subject").value.trim();
      const body = $("#draft-body").value.trim();

      if (!subject || !body) {
        toast("Subject and email body cannot be empty.");
        return;
      }

      const composeWindow = window.open("about:blank", "_blank");

      try {
        await api(`/api/founders/${encodeURIComponent(id)}/draft`, {
          method: "PUT",
          body: JSON.stringify({
            subject,
            body,
          }),
        });

        await api(`/api/founders/${encodeURIComponent(id)}/outreach`, {
          method: "PUT",
          body: JSON.stringify({
            status: "Opened in Gmail",
            note: `Approved for manual Gmail compose to ${recipient}; user must manually confirm sending`,
          }),
        });

        const query = new URLSearchParams({
          view: "cm",
          fs: "1",
          to: recipient,
          su: subject,
          body,
        });

        const gmailCompose = `https://mail.google.com/mail/?${query.toString()}`;

        if (composeWindow) {
          composeWindow.location.href = gmailCompose;
        } else {
          window.location.href =
            `mailto:${encodeURIComponent(recipient)}` +
            `?subject=${encodeURIComponent(subject)}` +
            `&body=${encodeURIComponent(body)}`;
        }

        toast(
          "Draft approved and opened in Gmail. After manually sending, update its tracker status to Sent.",
        );

        loadOverview();
      } catch (error) {
        if (composeWindow) {
          composeWindow.close();
        }

        toast(error.message || "Could not save the approved draft.");
      }
    });

    // Optional self-test button.

    const testSendButton = $("#test-send");

    if (testSendButton) {
      testSendButton.addEventListener("click", async () => {
        try {
          const result = await api("/api/test-send", {
            method: "POST",
            body: JSON.stringify({
              recipient: $("#test-recipient")?.value || "",
              subject: $("#draft-subject").value,
              body: $("#draft-body").value,
            }),
          });

          toast(result.status);
        } catch (error) {
          toast(error.message);
        }
      });
    }

    $("#back-detail").addEventListener("click", () => openFounder(id));
  } catch (error) {
    toast(error.message);
  }
}

// --------------------------------------------------
// STARTUP DETAILS
// --------------------------------------------------

async function openStartup(id) {
  try {
    activeStartup = id;

    const item = await api(`/api/startups/${encodeURIComponent(id)}`);

    $("#modal-content").innerHTML = `
      <div class="detail-header">

        <div class="company-mark">
          ${initials(item.company)}
        </div>

        <div>
          <h2>${escapeHtml(item.company)}</h2>
          <p>
            ${escapeHtml(item.sector)}
            ·
            ${escapeHtml(item.city)}
            ·
            ${escapeHtml(item.stage)}
          </p>
        </div>

        <div class="detail-score">
          ${Number(item.score) || 0}%

          <small style="
            display:block;
            font:500 9px 'DM Sans';
            color:#8793a2;
            text-align:right
          ">
            MATCH
          </small>
        </div>

      </div>

      <div class="detail-block">

        <h4>Why this is relevant</h4>

        <p>
          ${escapeHtml(safeArray(item.reasons).join(". "))}.
          This is a directional match based on the profile
          you supplied, not a claim of a current vacancy.
        </p>

      </div>

      <div class="detail-block">

        <h4>Company snapshot</h4>

        <p>${escapeHtml(item.description)}</p>

        <p style="margin-top:8px">

          <a
            href="${escapeHtml(item.website || "#")}"
            target="_blank"
            rel="noreferrer"
            style="color:#218675"
          >
            Company website ↗
          </a>

          <span style="color:#a0a9b4">
            · Dataset reference: ${escapeHtml(item.source)}
          </span>

        </p>

      </div>

      <div class="detail-block">

        <h4>Founders listed in the sample</h4>

        <div class="founder-chips">
          ${safeArray(item.founders)
            .map(
              (name) => `
            <span class="founder-chip">
              ${escapeHtml(name)}
            </span>
          `,
            )
            .join("")}
        </div>

        <p style="margin-top:9px;font-size:9px">
          Founder names are included for research context.
          No personal email address is inferred or displayed.
        </p>

      </div>

      <div class="detail-block">

        <h4>Profile overlap</h4>

        <div class="founder-chips">
          ${
            [
              ...safeArray(item.matched_skills),
              ...safeArray(item.matched_interests),
            ]
              .map(
                (term) => `
              <span class="founder-chip">
                ${escapeHtml(term)}
              </span>
            `,
              )
              .join("") ||
            '<span class="founder-chip">Review company context</span>'
          }
        </div>

      </div>

      <div class="detail-actions">

        <button class="primary-btn" id="draft-button">
          Create personalised draft
          <span>→</span>
        </button>

        <a
          class="secondary-btn"
          href="${escapeHtml(item.website || "#")}"
          target="_blank"
          rel="noreferrer"
        >
          Visit website ↗
        </a>

      </div>
    `;

    $("#modal").classList.remove("hidden");

    $("#draft-button").addEventListener("click", () => createDraft(id));
  } catch (error) {
    toast(error.message);
  }
}

// --------------------------------------------------
// STARTUP EMAIL DRAFT
// --------------------------------------------------

async function createDraft(id) {
  try {
    const draft = await api(`/api/startups/${encodeURIComponent(id)}/draft`, {
      method: "POST",
      body: JSON.stringify({}),
    });

    $("#modal-content").innerHTML = `
      <div class="eyebrow">
        A FIRST DRAFT, NOT A FINAL SEND
      </div>

      <h2 style="
        font:800 22px Manrope;
        margin:0 0 5px
      ">
        Make it sound like you.
      </h2>

      <p style="
        font-size:10px;
        color:#8490a0;
        margin:0
      ">
        Edit every line before you decide what to do next.
      </p>

      <div class="draft-fields">

        <label>
          Subject

          <input
            id="draft-subject"
            value="${escapeHtml(draft.subject)}"
          >
        </label>

        <label>
          Email body

          <textarea id="draft-body">${escapeHtml(draft.body)}</textarea>
        </label>

      </div>

      <div class="draft-warning">
        Assignment safety: this build does not send emails
        to founders. You can save the draft and track the
        next step. Test-send is restricted to a configured
        address you own.
      </div>

      <div class="detail-actions">

        <button class="primary-btn" id="save-draft">
          Save draft
          <span>✓</span>
        </button>

        <button class="secondary-btn" id="back-detail">
          Back to profile
        </button>

      </div>
    `;

    $("#save-draft").addEventListener("click", async () => {
      try {
        const subject = $("#draft-subject").value.trim();
        const body = $("#draft-body").value.trim();

        if (!subject || !body) {
          toast("Subject and email body cannot be empty.");
          return;
        }

        await api(`/api/startups/${encodeURIComponent(id)}/draft`, {
          method: "PUT",
          body: JSON.stringify({
            subject,
            body,
          }),
        });

        await api(`/api/startups/${encodeURIComponent(id)}/outreach`, {
          method: "PUT",
          body: JSON.stringify({
            status: "Draft ready",
            note: "",
          }),
        });

        toast("Draft saved to your outreach tracker.");

        $("#modal").classList.add("hidden");

        loadOverview();
      } catch (error) {
        toast(error.message);
      }
    });

    $("#back-detail").addEventListener("click", () => openStartup(id));
  } catch (error) {
    toast(error.message);
  }
}

// --------------------------------------------------
// MODAL CONTROLS
// --------------------------------------------------

$$("[data-close]").forEach((el) => {
  el.addEventListener("click", () => {
    $("#modal").classList.add("hidden");
  });
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    $("#modal")?.classList.add("hidden");
  }
});

// --------------------------------------------------
// PROFILE MANAGEMENT
// --------------------------------------------------

async function loadProfile() {
  try {
    const profile = await api("/api/profile");

    // Update sidebar from the saved profile.
    updateSidebarIdentity(profile.name);

    const form = $("#profile-form");

    if (!form) return;

    for (const [key, value] of Object.entries(profile)) {
      const field = form.elements.namedItem(key);

      if (!field) continue;

      field.value = Array.isArray(value) ? value.join(", ") : (value ?? "");
    }

    // Synchronise again after loading the saved name.
    updateSidebarIdentity(form.elements.namedItem("name")?.value || "");

    const message = $("#profile-message");

    if (message) {
      message.textContent = "";
    }
  } catch (error) {
    const message = $("#profile-message");

    if (message) {
      message.textContent = error.message;
    }

    toast(error.message);
  }
}

// --------------------------------------------------
// SAVE PROFILE
// --------------------------------------------------

if ($("#profile-form")) {
  $("#profile-form").addEventListener("submit", async (event) => {
    event.preventDefault();

    const form = event.currentTarget;
    const formData = new FormData(form);

    const payload = Object.fromEntries(formData.entries());

    const listFields = [
      "past_companies",
      "projects",
      "achievements",
      "skills",
      "interests",
      "target_roles",
      "preferred_sectors",
      "preferred_locations",
      "preferred_stages",
    ];

    for (const key of listFields) {
      payload[key] = String(payload[key] || "")
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean);
    }

    const message = $("#profile-message");

    try {
      await api("/api/profile", {
        method: "PUT",
        body: JSON.stringify(payload),
      });

      // Immediately update the sidebar after a successful save.
      updateSidebarIdentity(payload.name);

      if (message) {
        message.textContent =
          "Profile saved. Your founder ranking and email suggestions are updated.";
      }

      toast("Profile saved.");

      await loadOverview();
    } catch (error) {
      if (message) {
        message.textContent = error.message;
      }

      toast(error.message);
    }
  });
}

// --------------------------------------------------
// CV UPLOAD AND PROFILE EXTRACTION
// --------------------------------------------------

if ($("#resume-file")) {
  $("#resume-file").addEventListener("change", async (event) => {
    const file = event.target.files[0];

    if (!file) return;

    const resultElement = $("#resume-result");

    if (resultElement) {
      resultElement.textContent =
        "Reading your CV and extracting profile information...";
    }

    const form = new FormData();
    form.append("file", file);

    try {
      const response = await fetch("/api/profile/resume", {
        method: "POST",
        body: form,
      });

      const responseText = await response.text();

      let data = {};

      try {
        data = responseText ? JSON.parse(responseText) : {};
      } catch {
        throw new Error(
          `Server returned an invalid response (${response.status}). Check the FastAPI terminal for the actual error.`
        );
      }

      if (!response.ok) {
        throw new Error(
          data.detail || data.message || "Could not process your CV."
        );
      }

      const formElement = $("#profile-form");

      const suggestions = data.suggestions || {};

      const listFields = [
        "past_companies",
        "projects",
        "achievements",
        "skills",
        "interests",
        "target_roles",
        "preferred_sectors",
        "preferred_locations",
        "preferred_stages",
      ];

      // Populate extracted fields for user review.
      // The profile is not saved automatically.

      for (const key of listFields) {
        const field = formElement?.elements.namedItem(key);

        if (field && safeArray(suggestions[key]).length) {
          field.value = suggestions[key].join(", ");
        }
      }

      if (suggestions.education_summary) {
        const field = formElement?.elements.namedItem("education");

        if (field) {
          field.value = suggestions.education_summary.slice(0, 180);
        }
      }

      if (suggestions.experience_summary) {
        const field = formElement?.elements.namedItem("experience");

        if (field) {
          field.value = suggestions.experience_summary.slice(0, 1200);
        }
      }

      const recommendations = safeArray(data.recommended_founders);

      if (resultElement) {
        resultElement.innerHTML = `
            <b>${escapeHtml(data.message)}</b>

            <br><br>

            <b>Education signals</b>
            <br>
            ${escapeHtml(
              safeArray(suggestions.education_entries).join(" · ") ||
                "No clearly labelled education section detected",
            )}

            <br><br>

            <b>Experience signals</b>
            <br>
            ${escapeHtml(
              safeArray(suggestions.experience_entries).join(" · ") ||
                "No clearly labelled experience section detected",
            )}

            <br><br>

            <b>Previous companies</b>
            <br>
            ${escapeHtml(
              safeArray(suggestions.past_companies).join(", ") ||
                "Review work-history entries manually",
            )}

            <br><br>

            <b>Projects</b>
            <br>
            ${escapeHtml(
              safeArray(suggestions.project_entries).join(" · ") ||
                "No clearly labelled projects section detected",
            )}

            <br><br>

            <b>Achievements</b>
            <br>
            ${escapeHtml(
              safeArray(suggestions.achievement_entries).join(" · ") ||
                "No clearly labelled achievements section detected",
            )}

            <br><br>

            <b>Detected skills</b>
            <br>
            ${escapeHtml(
              safeArray(suggestions.skills).join(", ") ||
                "No known skills detected",
            )}

            <br><br>

            <b>Relevant interests</b>
            <br>
            ${escapeHtml(
              safeArray(suggestions.interests).join(", ") ||
                "No known interests detected",
            )}

            <br><br>

            <b>Suggested roles</b>
            <br>
            ${escapeHtml(
              safeArray(suggestions.target_roles).join(", ") ||
                "No role detected",
            )}

            <br><br>

            <b>Founders surfaced from this CV</b>
            <br>

            ${
              recommendations.length
                ? recommendations
                    .map(
                      (person) => `
                    <span class="resume-match">
                      <b>${escapeHtml(person.name)}</b>
                      ·
                      ${escapeHtml(person.company)}

                      <span>
                        ${escapeHtml(person.sector)}
                        ·
                        ${Number(person.score) || 0}%
                      </span>
                    </span>
                  `,
                    )
                    .join("")
                : "No recommendations yet. Review the extracted profile information and save it to explore matches."
            }

            <br><br>

            <small>
              ${Number(data.characters) || 0} characters extracted.
              The suggested fields are editable. Click Save profile
              to apply them and use them for founder matching.
            </small>
          `;
      }

      toast("CV analysed. Profile signals are ready for review.");
    } catch (error) {
      if (resultElement) {
        resultElement.textContent = error.message;
      }

      toast(error.message);
    }
  });
}

// --------------------------------------------------
// OUTREACH TRACKER
// --------------------------------------------------

async function loadTracker() {
  const trackerList = $("#tracker-list");

  if (!trackerList) return;

  try {
    const data = await api("/api/founders");

    const all = safeArray(data.items);

    const dashboard = await api("/api/dashboard");

    if (!isProfileReady(dashboard)) {
      showEmptyProfileMessage(
        trackerList,
        "Save your professional profile first. Your eligible founders and outreach activity will appear here.",
      );

      const summary = $("#tracker-summary");

      if (summary) {
        summary.innerHTML = "";
      }

      return;
    }

    const items = all.filter((item) => {
      const status = item.outreach?.status || "Not contacted";

      return status !== "Not contacted";
    });

    const statuses = [
      "Not contacted",
      "Draft ready",
      "Approved",
      "Opened in Gmail",
      "Sent",
      "Test sent",
      "Replied",
      "Follow-up",
      "Closed",
    ];

    const counts = Object.fromEntries(
      statuses.map((status) => [
        status,
        all.filter((item) => {
          return (item.outreach?.status || "Not contacted") === status;
        }).length,
      ]),
    );

    const summary = $("#tracker-summary");

    if (summary) {
      summary.innerHTML = [
        "Draft ready",
        "Approved",
        "Opened in Gmail",
        "Sent",
        "Test sent",
        "Replied",
        "Follow-up",
        "Closed",
      ]
        .map(
          (status) => `
        <div class="tracker-chip">
          <b>${counts[status]}</b>
          <span>${escapeHtml(status)}</span>
        </div>
      `,
        )
        .join("");
    }

    if (!items.length) {
      showError(
        trackerList,
        "Your tracker is ready. Create a founder draft to start organising outreach. Each founder will appear here once outreach activity is recorded.",
      );

      return;
    }

    trackerList.innerHTML = items
      .map(
        (item) => `
      <div class="tracker-row">

        <div>
          <b>
            ${escapeHtml(item.name)}
            ·
            ${escapeHtml(item.company)}
          </b>

          <small>
            ${escapeHtml(item.sector)}
            · Updated
            ${escapeHtml((item.outreach?.updated_at || "").slice(0, 16))}
          </small>
        </div>

        <select data-status="${escapeHtml(item.id)}">
          ${statuses
            .map(
              (status) => `
            <option
              value="${escapeHtml(status)}"
              ${status === item.outreach?.status ? "selected" : ""}
            >
              ${escapeHtml(status)}
            </option>
          `,
            )
            .join("")}
        </select>

        <button
          type="button"
          data-edit="${escapeHtml(item.id)}"
        >
          Open profile ↗
        </button>

      </div>
    `,
      )
      .join("");

    $$("[data-status]", trackerList).forEach((select) => {
      select.addEventListener("change", async () => {
        try {
          await api(
            `/api/founders/${encodeURIComponent(select.dataset.status)}/outreach`,
            {
              method: "PUT",
              body: JSON.stringify({
                status: select.value,
                note: "",
              }),
            },
          );

          toast("Outreach status updated.");

          await loadTracker();

          loadOverview();
        } catch (error) {
          toast(error.message);
          loadTracker();
        }
      });
    });

    $$("[data-edit]", trackerList).forEach((button) => {
      button.addEventListener("click", () => {
        openFounder(button.dataset.edit);
      });
    });
  } catch (error) {
    showError(trackerList, error.message);
    toast(error.message);
  }
}

// --------------------------------------------------
// APPLICATION START
// --------------------------------------------------

async function initialiseApp() {
  try {
    await loadOverview();
  } catch (error) {
    toast(error.message);
  }
}

initialiseApp();