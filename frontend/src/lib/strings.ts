/**
 * Every user-visible string lives here (P3 plan Q10). Tests in `strings.test.ts` fail when a
 * component renders literal text, so translations and copy changes have exactly one home.
 */
export const strings = {
  appName: "Pharmacy Inventory",
  login: {
    title: "Sign in",
    subtitle: "Use the account your pharmacy administrator created for you.",
    emailLabel: "Email",
    passwordLabel: "Password",
    submit: "Sign in",
    submitting: "Signing in…",
    expired: "Your session has expired. Please sign in again.",
    wrongCredentials: "The email or password is incorrect.",
    validation: "Enter a valid email address and your password.",
    tooManyAttempts: "Too many failed attempts. Wait a few minutes and try again.",
    network: "We could not reach the server. Check your connection and try again.",
    unexpected: "Something went wrong. Please try again.",
    emptyEmail: "Enter your email address.",
    emptyPassword: "Enter your password.",
  },
  home: {
    title: "Pharmacy Inventory",
    signedInAs: "Signed in as",
    logout: "Sign out",
    loggingOut: "Signing out…",
    loading: "Checking your session…",
    loadError: "We could not load your session. Please sign in again.",
  },
  errors: {
    network: "We could not reach the server. Check your connection and try again.",
    unexpected: "Something went wrong. Please try again.",
    invalidResponse: "The server returned an unexpected response.",
  },
} as const;
