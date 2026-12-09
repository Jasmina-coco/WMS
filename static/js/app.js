// Tizim sahifalari uchun kichik yordamchi skriptlar.
// Framework ishlatilmagan — faqat brauzerning o'z imkoniyatlari.

document.addEventListener("DOMContentLoaded", () => {
  setupMobileMenu();
  setupConfirmButtons();
  setupLineFormset();
  setupLocationFilter();
  setupCountForm();
  setupFileInputs();
  setupAutoSubmitFilters();
  setupSeriesSwitch();
  setupRowLinks();
});

// Sahifadagi tarjima qilingan matnlar <body data-i18n-...> atributlarida keladi
function t(key, fallback) {
  return document.body.dataset[key] || fallback;
}

// Telefonda chap menyuni ochish/yopish: tugma, fon (backdrop) yoki Esc bilan
function setupMobileMenu() {
  const toggle = document.querySelector(".menu-toggle");
  const sidebar = document.querySelector(".sidebar");
  const backdrop = document.querySelector(".sidebar-backdrop");
  if (!toggle || !sidebar) return;

  const setOpen = (open) => {
    sidebar.classList.toggle("open", open);
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
    document.body.classList.toggle("menu-open", open);
    if (backdrop) backdrop.hidden = !open;
    if (open) {
      const first = sidebar.querySelector(".nav-link");
      if (first) first.focus();
    }
  };

  toggle.addEventListener("click", () => setOpen(!sidebar.classList.contains("open")));
  if (backdrop) backdrop.addEventListener("click", () => setOpen(false));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && sidebar.classList.contains("open")) {
      setOpen(false);
      toggle.focus();
    }
  });
  // Ekran kengaysa (telefonni yon tomonga burish) menyu holati tozalansin
  window.matchMedia("(min-width: 901px)").addEventListener("change", (event) => {
    if (event.matches) setOpen(false);
  });
}

// data-confirm="..." bo'lgan tugma bosilganda tasdiq so'raymiz.
// Qoldiqni o'zgartiradigan amallar tasodifan bosilib ketmasligi uchun.
function setupConfirmButtons() {
  document.querySelectorAll("[data-confirm]").forEach((button) => {
    button.addEventListener("click", (event) => {
      if (!window.confirm(button.dataset.confirm)) {
        event.preventDefault();
      }
    });
  });
}

// Hujjat qatorlari: "Qator qo'shish" tugmasi yashirin shablondan yangi qator yasaydi.
// Django formset uchun TOTAL_FORMS sonini ham oshirib qo'yish shart.
function setupLineFormset() {
  const table = document.querySelector("[data-formset]");
  if (!table) return;

  const prefix = table.dataset.formset;
  const body = table.querySelector("tbody");
  const template = document.getElementById("empty-line");
  const totalInput = document.getElementById(`id_${prefix}-TOTAL_FORMS`);
  const addButton = document.querySelector("[data-add-line]");

  addButton.addEventListener("click", () => {
    const index = Number(totalInput.value);
    const html = template.innerHTML.replace(/__prefix__/g, index);
    body.insertAdjacentHTML("beforeend", html);
    totalInput.value = index + 1;
    document.dispatchEvent(new CustomEvent("lines:added", { detail: body.lastElementChild }));
    body.lastElementChild.querySelector("select, input")?.focus();
  });

  // Yangi qo'shilgan (hali saqlanmagan) qatorni shunchaki olib tashlaymiz,
  // saqlangan qatorda esa DELETE belgisini qo'yib, qatorni yashiramiz
  body.addEventListener("click", (event) => {
    const button = event.target.closest("[data-remove-line]");
    if (!button) return;
    const row = button.closest("tr");
    const errorRow = row.nextElementSibling;
    if (errorRow && errorRow.classList.contains("line-errors")) errorRow.classList.add("hidden");
    const deleteBox = row.querySelector('input[name$="-DELETE"]');
    const idInput = row.querySelector('input[name$="-id"]');
    if (idInput && idInput.value) {
      deleteBox.checked = true;
      row.classList.add("hidden");
    } else {
      row.querySelectorAll("select, input").forEach((el) => {
        if (el.type !== "hidden") el.value = "";
      });
      row.classList.add("hidden");
    }
  });
}

// Filtrdagi select o'zgarsa, forma o'zi yuboriladi
function setupAutoSubmitFilters() {
  document.querySelectorAll(".filters select").forEach((select) => {
    select.addEventListener("change", () => select.form.submit());
  });
}

// Bosh sahifadagi "Kirim / Chiqim" almashtirgichi: grafikda qaysi qatorlar ko'rinishini tanlaydi
function setupSeriesSwitch() {
  const switcher = document.querySelector("[data-switch]");
  if (!switcher) return;
  const card = switcher.closest(".card");

  switcher.addEventListener("click", (event) => {
    const button = event.target.closest("[data-show]");
    if (!button) return;
    switcher.querySelectorAll("button").forEach((b) => b.classList.toggle("active", b === button));
    card.querySelectorAll("[data-series]").forEach((el) => {
      el.classList.toggle("shown", el.dataset.series === button.dataset.show);
    });
  });
}

// Hujjat formasi: "Joy" ro'yxatida faqat tanlangan omborning yacheykalari ko'rinadi.
// Ko'chirishda "Qayerga" ro'yxati qabul qiluvchi omborga qarab saralanadi.
function setupLocationFilter() {
  const source = document.getElementById("id_warehouse");
  const table = document.querySelector("[data-formset]");
  if (!source || !table) return;
  const dest = document.getElementById("id_dest_warehouse");

  // keep=true: sahifa ochilganda server qaytargan tanlov o'chirilmaydi —
  // foydalanuvchi xatoni ko'rib, o'zi tuzatadi. Ombor almashtirilsa, tozalanadi.
  const filterSelect = (select, warehouseId, keep) => {
    const current = select.selectedOptions[0];
    select.querySelectorAll("option[data-warehouse]").forEach((option) => {
      const match = !warehouseId || option.dataset.warehouse === warehouseId;
      const show = match || (keep && option === current);
      option.hidden = !show;
      option.disabled = !show;
    });
    if (current && current.disabled) select.value = "";
  };

  const apply = (root = document, keep = false) => {
    root.querySelectorAll('select[name$="-location"]').forEach((select) =>
      filterSelect(select, source.value, keep)
    );
    root.querySelectorAll('select[name$="-to_location"]').forEach((select) =>
      filterSelect(select, dest ? dest.value : source.value, keep)
    );
  };

  source.addEventListener("change", () => apply());
  dest?.addEventListener("change", () => apply());
  document.addEventListener("lines:added", (event) => apply(event.detail));
  apply(document, true);
}

// Inventarizatsiya: "Farq" ustuni yozish paytida yangilanadi, manfiy son
// darhol shu qatorning o'zida ko'rsatiladi va forma yuborilmaydi.
function setupCountForm() {
  const form = document.querySelector("[data-count-form]");
  if (!form) return;

  const format = (value) => {
    const rounded = Math.round(value * 1000) / 1000;
    return String(rounded);
  };

  const update = (input) => {
    const row = input.closest("tr");
    const cell = row.querySelector("[data-diff]");
    const error = row.querySelector("[data-count-error]");
    const raw = input.value.trim().replace(",", ".");
    const number = Number(raw);
    const negative = input.validity.badInput || (raw !== "" && (isNaN(number) || number < 0));
    const fraction = !negative && raw !== "" && input.dataset.whole && !Number.isInteger(number);
    const invalid = negative || fraction;

    input.classList.toggle("invalid", invalid);
    if (error) {
      error.textContent = fraction ? form.dataset.msgWhole : form.dataset.msgNegative;
      error.classList.toggle("hidden", !invalid);
    }
    if (!cell) return invalid;
    cell.classList.remove("plus", "minus");
    if (raw === "" || invalid) {
      cell.textContent = "—";
      return invalid;
    }
    const diff = Number(raw) - Number(input.dataset.system || 0);
    cell.textContent = (diff > 0 ? "+" : "") + format(diff);
    if (diff > 0) cell.classList.add("plus");
    if (diff < 0) cell.classList.add("minus");
    return invalid;
  };

  const inputs = form.querySelectorAll("input[data-system]");
  inputs.forEach((input) => {
    input.addEventListener("input", () => update(input));
    update(input);
  });

  form.addEventListener("submit", (event) => {
    let firstBad = null;
    inputs.forEach((input) => {
      if (update(input) && !firstBad) firstBad = input;
    });
    if (firstBad) {
      event.preventDefault();
      firstBad.scrollIntoView({ block: "center", behavior: "smooth" });
      firstBad.focus({ preventScroll: true });
    }
  });
}

// Fayl tanlash: brauzerning inglizcha "Choose File / No file chosen" o'rniga
// tizim tilidagi tugma va fayl nomi.
function setupFileInputs() {
  document.querySelectorAll('input[type="file"]').forEach((input) => {
    if (input.dataset.enhanced) return;
    input.dataset.enhanced = "1";

    const wrap = document.createElement("label");
    wrap.className = "file-pick";
    const button = document.createElement("span");
    button.className = "btn btn-sm";
    button.textContent = t("i18nChooseFile", "Fayl tanlash");
    const name = document.createElement("span");
    name.className = "file-name muted small";
    name.textContent = t("i18nNoFile", "Fayl tanlanmagan");

    input.parentNode.insertBefore(wrap, input);
    wrap.append(input, button, name);
    input.classList.add("file-native");

    input.addEventListener("change", () => {
      const file = input.files && input.files[0];
      name.textContent = file ? file.name : t("i18nNoFile", "Fayl tanlanmagan");
    });
  });
}


// Jadval qatorining istalgan joyini bosish — hujjatni ochadi.
// Ichidagi havola/tugma o'zi ishlaydi; matnni belgilayotganda ochilmaydi.
function setupRowLinks() {
  document.querySelectorAll("tr[data-href]").forEach((row) => {
    row.addEventListener("click", (event) => {
      if (event.target.closest("a, button, input, select, label")) return;
      if (window.getSelection().toString()) return;
      if (event.metaKey || event.ctrlKey) {
        window.open(row.dataset.href, "_blank");
      } else {
        window.location.href = row.dataset.href;
      }
    });
  });
}
