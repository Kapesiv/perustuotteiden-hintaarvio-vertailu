const basketForm = document.querySelector("#basket-form");
const dashboardContent = document.querySelector("#dashboard-content");
const basketInputs = Array.from(document.querySelectorAll("[data-product-id]"));
const basketStatus = document.querySelector("#basket-status");
const basketStorageKey = "halvin_ostoskori_basket";

const presets = {
  default: {
    chicken_mince: 1,
    beef_mince: 1,
    eggs_10: 1,
    milk_1l: 2,
    oat_drink_1l: 1,
    pasta_1kg: 1,
    rice_1kg: 1,
    bananas_1kg: 1,
  },
  protein: {
    chicken_mince: 2,
    beef_mince: 2,
    eggs_10: 2,
    milk_1l: 1,
    oat_drink_1l: 0,
    pasta_1kg: 0,
    rice_1kg: 0,
    bananas_1kg: 1,
  },
  budget: {
    chicken_mince: 1,
    beef_mince: 0,
    eggs_10: 1,
    milk_1l: 2,
    oat_drink_1l: 0,
    pasta_1kg: 2,
    rice_1kg: 1,
    bananas_1kg: 1,
  },
};

let submitTimer;
let activeStoreFilter = "all";
let pendingController;
let activeRequestId = 0;
let renderedQueryString = window.location.search.replace(/^\?/, "");

const setBasketStatus = (message, state = "idle") => {
  if (!basketStatus) {
    return;
  }

  basketStatus.textContent = message;
  basketStatus.dataset.state = state;
};

const setLoadingState = (isLoading) => {
  if (!dashboardContent) {
    return;
  }

  dashboardContent.classList.toggle("is-updating", isLoading);
};

const saveBasket = () => {
  if (!basketInputs.length) {
    return;
  }

  const basket = {};
  basketInputs.forEach((input) => {
    basket[input.dataset.productId] = Number.parseInt(input.value || "0", 10) || 0;
  });
  window.localStorage.setItem(basketStorageKey, JSON.stringify(basket));
};

const buildBasketQuery = () => {
  const params = new URLSearchParams();
  basketInputs.forEach((input) => {
    params.set(input.name, input.value || "0");
  });
  return params.toString();
};

const applyStoreFilter = (store = activeStoreFilter) => {
  activeStoreFilter = store;

  document.querySelectorAll("[data-store]").forEach((button) => {
    button.classList.toggle("is-active", button.dataset.store === store);
  });

  document.querySelectorAll("[data-store-row]").forEach((row) => {
    row.hidden = !(store === "all" || row.dataset.storeRow === store);
  });

  document.querySelectorAll("[data-store-column], [data-store-cell]").forEach((cell) => {
    const key = cell.dataset.storeColumn || cell.dataset.storeCell;
    cell.hidden = !(store === "all" || key === store);
  });
};

const refreshDashboard = async () => {
  if (!basketForm || !dashboardContent) {
    return;
  }

  saveBasket();

  const queryString = buildBasketQuery();
  if (queryString === renderedQueryString && dashboardContent.children.length > 0) {
    applyStoreFilter(activeStoreFilter);
    return;
  }

  window.history.replaceState({}, "", `${window.location.pathname}?${queryString}`);

  if (pendingController) {
    pendingController.abort();
  }

  const requestId = ++activeRequestId;
  pendingController = new AbortController();
  setLoadingState(true);
  setBasketStatus("Paivitetaan vertailua...", "loading");

  try {
    const response = await fetch(`/partial/dashboard?${queryString}`, {
      headers: {
        "X-Requested-With": "fetch",
      },
      signal: pendingController.signal,
    });

    if (!response.ok) {
      throw new Error(`Unexpected status ${response.status}`);
    }

    if (requestId !== activeRequestId) {
      return;
    }

    dashboardContent.innerHTML = await response.text();
    renderedQueryString = queryString;
    applyStoreFilter(activeStoreFilter);
    setBasketStatus("Vertailu paivittyi automaattisesti.", "ok");
  } catch (error) {
    if (error.name !== "AbortError" && requestId === activeRequestId) {
      console.error(error);
      setBasketStatus("Paivitys epaonnistui. Yrita uudelleen.", "error");
    }
  } finally {
    if (requestId === activeRequestId) {
      setLoadingState(false);
    }
  }
};

const scheduleDashboardRefresh = () => {
  clearTimeout(submitTimer);
  submitTimer = window.setTimeout(refreshDashboard, 220);
};

const restoreBasket = () => {
  if (!basketForm || !basketInputs.length) {
    return;
  }

  const params = new URLSearchParams(window.location.search);
  const hasExplicitBasket = basketInputs.some((input) => params.has(input.name));
  if (hasExplicitBasket) {
    saveBasket();
    applyStoreFilter(activeStoreFilter);
    return;
  }

  const stored = window.localStorage.getItem(basketStorageKey);
  if (!stored) {
    applyStoreFilter(activeStoreFilter);
    return;
  }

  let basket;
  try {
    basket = JSON.parse(stored);
  } catch {
    applyStoreFilter(activeStoreFilter);
    return;
  }

  let changed = false;
  basketInputs.forEach((input) => {
    const nextValue = String(basket[input.dataset.productId] ?? input.value);
    if (input.value !== nextValue) {
      input.value = nextValue;
      changed = true;
    }
  });

  if (changed) {
    refreshDashboard();
    return;
  }

  applyStoreFilter(activeStoreFilter);
};

document.addEventListener("click", (event) => {
  const filterButton = event.target.closest("[data-store]");
  if (filterButton) {
    applyStoreFilter(filterButton.dataset.store);
    return;
  }

  const presetButton = event.target.closest("[data-preset]");
  if (!presetButton) {
    return;
  }

  const preset = presets[presetButton.dataset.preset];
  if (!preset) {
    return;
  }

  basketInputs.forEach((input) => {
    input.value = preset[input.dataset.productId] ?? 0;
  });
  saveBasket();
  refreshDashboard();
});

if (basketForm) {
  basketForm.addEventListener("submit", (event) => {
    event.preventDefault();
    refreshDashboard();
  });
}

basketInputs.forEach((input) => {
  input.addEventListener("input", () => {
    saveBasket();
    scheduleDashboardRefresh();
  });
});

restoreBasket();
