// Black Raven Studios details shown on the BRI website and in the application.
// Source of truth: brs-control-centre src/lib/site-navigation.ts (published company details).
// One place to change; nothing here is secret.
export const BRS = Object.freeze({
  name: 'Black Raven Studios',
  website: 'https://blackravenstudios.nl',
  kvk: '42086338',
  vat: 'NL005485728B66',
  street: 'Hippodamusruimte 8',
  postalCode: '2728 NL',
  city: 'Zoetermeer',
  country: 'Netherlands',
  contactEmail: 'info@brstudios.nl',
  privacyUrl: 'https://blackravenstudios.nl/privacy',
});

// The existing BRS client portal login (BRS website portal switch ?portal=clients).
// BRI does not run its own support portal and passes no BRI credentials to it.
export const BRS_SUPPORT_URL = 'https://blackravenstudios.nl/login?portal=clients';

// Secure attributes for every link that leaves BRI: a new tab keeps the BRI session
// in place; noopener/noreferrer stop the portal from reaching or learning the BRI page.
export const EXTERNAL_LINK = Object.freeze({ target: '_blank', rel: 'noopener noreferrer', referrerPolicy: 'no-referrer' });
