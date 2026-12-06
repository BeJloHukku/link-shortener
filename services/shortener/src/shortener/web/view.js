const numberFormat = new Intl.NumberFormat("ru");

export function notice(element, message, error = false) {
  element.textContent = message;
  element.classList.toggle("is-error", error);
  element.hidden = !message;
}

function safeAddress(value) {
  try {
    const url = new URL(value);
    return ["http:", "https:"].includes(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}

function button(label, action, code) {
  const element = document.createElement("button");
  element.type = "button";
  element.className = action === "delete" ? "quiet remove-button" : "quiet";
  element.textContent = label;
  element.dataset.action = action;
  element.dataset.code = code;
  return element;
}

function renderLink(link) {
  const row = document.createElement("li");
  row.className = "card link-row";

  const addresses = document.createElement("div");
  addresses.className = "link-addresses";
  const href = safeAddress(link.short_url);
  const address = document.createElement(href ? "a" : "span");
  address.className = "short-address";
  address.textContent = link.short_url;
  if (href) {
    address.href = href;
    address.target = "_blank";
    address.rel = "noopener noreferrer";
  }
  const destination = document.createElement("p");
  destination.className = "destination";
  destination.textContent = link.target_url;
  addresses.append(address, destination);

  const actions = document.createElement("div");
  actions.className = "actions";
  if (href) actions.append(button("Копировать", "copy", link.code));
  actions.append(
    button("Изменить", "edit", link.code),
    button("Статистика", "stats", link.code),
    button("Удалить", "delete", link.code),
  );
  row.append(addresses, actions);
  return row;
}

export function renderLinks(list, empty, links) {
  list.replaceChildren(...links.map(renderLink));
  list.hidden = links.length === 0;
  empty.hidden = links.length !== 0;
}

export function renderStatistics(table, rows, versions) {
  rows.replaceChildren(...versions.map((version, index) => {
    const row = document.createElement("tr");
    for (const value of [index + 1, version.target_url, numberFormat.format(version.click_count)]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.append(cell);
    }
    return row;
  }));
  table.hidden = versions.length === 0;
}

export function busy(form, active) {
  form.setAttribute("aria-busy", String(active));
  form.querySelector('button[type="submit"]').disabled = active;
}
