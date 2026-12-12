import { assertLocalizationPort } from "../../contracts/localization.mjs";
import {
  assertLocaleProfile,
  canonicalizeLocale,
} from "../../contracts/locale-profile.mjs";

const RELATIVE_TIME_UNITS = Object.freeze(new Set([
  "year",
  "quarter",
  "month",
  "week",
  "day",
  "hour",
  "minute",
  "second",
]));

const DISPLAY_NAME_TYPES = Object.freeze(new Set([
  "language",
  "region",
  "script",
  "currency",
  "calendar",
  "dateTimeField",
]));

const CURRENCY_OPTION_KEYS = Object.freeze([
  "currency",
  "currencyDisplay",
  "currencySign",
]);

const UNIT_OPTION_KEYS = Object.freeze([
  "unit",
  "unitDisplay",
]);

function assertOptions(value, label) {
  if (value === undefined) return {};
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    throw new TypeError(`${label} options must be an object`);
  }
  return { ...value };
}

function assertFiniteNumber(value, label) {
  if (!Number.isFinite(value)) {
    throw new TypeError(`${label} must be a finite number`);
  }
  return value;
}

function assertIdentifier(value, label, maxLength = 64) {
  if (typeof value !== "string") {
    throw new TypeError(`${label} must be a string`);
  }
  const text = value.trim();
  if (!text || text.length > maxLength) {
    throw new TypeError(`${label} must be a non-empty string up to ${maxLength} characters`);
  }
  return text;
}

function assertDisplayText(value, label, maxLength = 1024) {
  if (typeof value !== "string") {
    throw new TypeError(`${label} must be a string`);
  }
  if (!value.trim() || value.length > maxLength) {
    throw new TypeError(`${label} must be non-empty text up to ${maxLength} characters`);
  }
  return value;
}

function assertDateValue(value) {
  let date;
  if (value instanceof Date) {
    date = new Date(value.getTime());
  } else if (typeof value === "number" && Number.isFinite(value)) {
    date = new Date(value);
  } else {
    throw new TypeError("Date value must be a Date or finite epoch-millisecond number");
  }
  if (Number.isNaN(date.getTime())) {
    throw new TypeError("Date value must be valid");
  }
  return date;
}

function assertListItems(value) {
  if (!Array.isArray(value)) {
    throw new TypeError("List value must be an array");
  }
  return value.map((item) => assertDisplayText(item, "List item"));
}

function assertStyle(options, expected, label) {
  if (options.style !== undefined && options.style !== expected) {
    throw new TypeError(`${label} style cannot be overridden`);
  }
}

function rejectOptions(options, keys, label) {
  for (const key of keys) {
    if (options[key] !== undefined) {
      throw new TypeError(`${label} option ${key} is not allowed`);
    }
  }
}

function activeLocale(localization) {
  const locale = canonicalizeLocale(localization.getLocale());
  const profile = assertLocaleProfile(localization.getProfile());
  if (profile.locale !== locale) {
    throw new TypeError("Localization port locale/profile mismatch");
  }
  return locale;
}

// Constructing an Intl formatter costs orders of magnitude more than using
// one (measured ~0.2-0.4 ms per DateTimeFormat), and list renders format one
// value per row: a 64-entry notification render or a 500-event diagnostic
// review must not pay construction per row. Formatters are cached per
// formatting instance, keyed by kind, active locale and the exact resolved
// options, so a locale switch or different options never reuse a stale
// formatter. The cache is bounded; overflow clears it instead of growing.
const MAX_CACHED_FORMATTERS = 32;

function formatterCacheKey(kind, locale, options) {
  const entries = Object.entries(options)
    .filter(([, value]) => value !== undefined)
    .sort(([left], [right]) => (left < right ? -1 : left > right ? 1 : 0));
  if (entries.some(([, value]) => value !== null && typeof value === "object")) {
    return null;
  }
  return JSON.stringify([kind, locale, entries]);
}

export function createLocaleFormatting(localization) {
  const port = assertLocalizationPort(localization);
  const cache = new Map();

  const cachedFormatter = (kind, locale, options, construct) => {
    const key = formatterCacheKey(kind, locale, options);
    if (key === null) return construct();
    let formatter = cache.get(key);
    if (formatter === undefined) {
      formatter = construct();
      if (cache.size >= MAX_CACHED_FORMATTERS) cache.clear();
      cache.set(key, formatter);
    }
    return formatter;
  };

  return Object.freeze({
    formatDate(value, options) {
      const resolved = assertOptions(options, "Date formatting");
      const locale = activeLocale(port);
      return cachedFormatter("date", locale, resolved, () =>
        new Intl.DateTimeFormat(locale, resolved)).format(assertDateValue(value));
    },

    formatNumber(value, options) {
      const requested = assertOptions(options, "Number formatting");
      assertStyle(requested, "decimal", "Number formatting");
      const resolved = { ...requested, style: "decimal" };
      rejectOptions(resolved, [...CURRENCY_OPTION_KEYS, ...UNIT_OPTION_KEYS], "Number formatting");
      const locale = activeLocale(port);
      return cachedFormatter("number", locale, resolved, () =>
        new Intl.NumberFormat(locale, resolved)).format(assertFiniteNumber(value, "Number value"));
    },

    formatPercent(value, options) {
      const requested = assertOptions(options, "Percent formatting");
      assertStyle(requested, "percent", "Percent formatting");
      const resolved = { ...requested, style: "percent" };
      rejectOptions(resolved, [...CURRENCY_OPTION_KEYS, ...UNIT_OPTION_KEYS], "Percent formatting");
      const locale = activeLocale(port);
      return cachedFormatter("number", locale, resolved, () =>
        new Intl.NumberFormat(locale, resolved)).format(assertFiniteNumber(value, "Percent value"));
    },

    formatCurrency(value, currency, options) {
      const code = assertIdentifier(currency, "Currency code").toUpperCase();
      if (!/^[A-Z]{3}$/.test(code)) {
        throw new TypeError("Currency code must be a three-letter currency code");
      }
      const resolved = assertOptions(options, "Currency formatting");
      assertStyle(resolved, "currency", "Currency formatting");
      rejectOptions(resolved, UNIT_OPTION_KEYS, "Currency formatting");
      if (resolved.currency !== undefined) {
        const optionCurrency = assertIdentifier(resolved.currency, "Currency formatting currency")
          .toUpperCase();
        if (optionCurrency !== code) {
          throw new TypeError("Currency formatting currency must match the explicit currency code");
        }
      }
      const finalOptions = { ...resolved, style: "currency", currency: code };
      const locale = activeLocale(port);
      return cachedFormatter("number", locale, finalOptions, () =>
        new Intl.NumberFormat(locale, finalOptions))
        .format(assertFiniteNumber(value, "Currency value"));
    },

    formatUnit(value, unit, options) {
      const unitId = assertIdentifier(unit, "Unit id");
      const resolved = assertOptions(options, "Unit formatting");
      assertStyle(resolved, "unit", "Unit formatting");
      rejectOptions(resolved, CURRENCY_OPTION_KEYS, "Unit formatting");
      if (resolved.unit !== undefined) {
        const optionUnit = assertIdentifier(resolved.unit, "Unit formatting unit");
        if (optionUnit !== unitId) {
          throw new TypeError("Unit formatting unit must match the explicit unit id");
        }
      }
      const finalOptions = { ...resolved, style: "unit", unit: unitId };
      const locale = activeLocale(port);
      return cachedFormatter("number", locale, finalOptions, () =>
        new Intl.NumberFormat(locale, finalOptions))
        .format(assertFiniteNumber(value, "Unit value"));
    },

    formatList(values, options) {
      const resolved = assertOptions(options, "List formatting");
      const locale = activeLocale(port);
      return cachedFormatter("list", locale, resolved, () =>
        new Intl.ListFormat(locale, resolved)).format(assertListItems(values));
    },

    formatRelativeTime(value, unit, options) {
      const unitId = assertIdentifier(unit, "Relative time unit", 16);
      if (!RELATIVE_TIME_UNITS.has(unitId)) {
        throw new TypeError(`Unsupported relative time unit: ${unitId}`);
      }
      const resolved = assertOptions(options, "Relative time formatting");
      const locale = activeLocale(port);
      return cachedFormatter("relative-time", locale, resolved, () =>
        new Intl.RelativeTimeFormat(locale, resolved))
        .format(assertFiniteNumber(value, "Relative time value"), unitId);
    },

    selectPlural(value, options) {
      const resolved = assertOptions(options, "Plural selection");
      const locale = activeLocale(port);
      return cachedFormatter("plural", locale, resolved, () =>
        new Intl.PluralRules(locale, resolved))
        .select(assertFiniteNumber(value, "Plural value"));
    },

    formatDisplayName(value, type, options) {
      const code = assertIdentifier(value, "Display name code");
      const displayType = assertIdentifier(type, "Display name type", 16);
      if (!DISPLAY_NAME_TYPES.has(displayType)) {
        throw new TypeError(`Unsupported display name type: ${displayType}`);
      }
      const resolved = assertOptions(options, "Display name formatting");
      if (resolved.type !== undefined) {
        const optionType = assertIdentifier(resolved.type, "Display name formatting type", 16);
        if (optionType !== displayType) {
          throw new TypeError("Display name formatting type must match the explicit type");
        }
      }
      const finalOptions = { ...resolved, type: displayType };
      const locale = activeLocale(port);
      return cachedFormatter("display-names", locale, finalOptions, () =>
        new Intl.DisplayNames(locale, finalOptions)).of(code);
    },
  });
}
