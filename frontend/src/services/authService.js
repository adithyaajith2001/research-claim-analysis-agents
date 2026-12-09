// Accounts for ResearchClaimAI.
//
// Sign-in uses Firebase (email/password and Google). The browser sends the
// Firebase ID token to the backend, which verifies it with Google and
// returns its own signed token (backend/auth.py). The browser keeps only
// the current session: name, email and that token, sent with every request.
//
// If email/password sign-in is not switched on in the Firebase console, the
// backend's own accounts are used instead (fine on a laptop; on a host that
// wipes its disk on restart, switch Firebase email/password on).

import axios from "axios";
import {
  createUserWithEmailAndPassword,
  signInWithEmailAndPassword,
  updateProfile
} from "firebase/auth";
import { auth } from "../firebase";

export const API_BASE_URL =
  import.meta.env.VITE_API_URL || "http://localhost:8000";

const SESSION_KEY = "loggedInUser";

function read(key, fallback) {
  try {
    const raw = localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch {
    return fallback;
  }
}

function write(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* storage unavailable: ignore */
  }
}

function normaliseEmail(email) {
  return String(email || "").trim().toLowerCase();
}

function errorMessage(error, fallback) {
  const detail = error?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (error?.request && !error?.response) {
    return `Could not reach the ResearchClaimAI server at ${API_BASE_URL}.`;
  }
  return fallback;
}

async function post(path, body, headers = {}) {
  try {
    const response = await axios.post(`${API_BASE_URL}${path}`, body, {
      headers: { "Content-Type": "application/json", ...headers },
      timeout: 20000
    });
    return response.data;
  } catch (error) {
    throw new Error(errorMessage(error, "Something went wrong. Please try again."));
  }
}

const FIREBASE_MESSAGES = {
  "auth/email-already-in-use": "An account with this email already exists. Please log in.",
  "auth/invalid-email": "Please enter a valid email address.",
  "auth/weak-password": "Use a password of at least 8 characters.",
  "auth/invalid-credential": "Invalid email or password. Please try again.",
  "auth/wrong-password": "Invalid email or password. Please try again.",
  "auth/user-not-found": "Invalid email or password. Please try again.",
  "auth/too-many-requests": "Too many attempts. Please wait a minute and try again.",
  "auth/network-request-failed": "No internet connection. Please try again."
};

const firebaseUnavailable = (error) =>
  ["auth/operation-not-allowed", "auth/configuration-not-found"].includes(error?.code);

function friendly(error) {
  return new Error(FIREBASE_MESSAGES[error?.code] || error?.message || "Sign-in failed.");
}

// Exchange a signed-in Firebase user for the backend's session token.
export async function loginWithFirebase(firebaseUser) {
  const idToken = await firebaseUser.getIdToken(true);
  const session = await post("/api/auth/firebase", { id_token: idToken });
  setSession({ ...session, photoURL: session.photoURL || firebaseUser.photoURL });
  return session;
}

export const loginWithGoogle = loginWithFirebase;

export async function registerUser({ name, email, password }) {
  const cleanName = String(name || "").trim();
  const cleanEmail = normaliseEmail(email);
  try {
    const { user } = await createUserWithEmailAndPassword(auth, cleanEmail, password);
    if (cleanName) await updateProfile(user, { displayName: cleanName });
    return await loginWithFirebase(user);
  } catch (error) {
    if (!firebaseUnavailable(error)) throw friendly(error);
  }
  const session = await post("/api/auth/signup", { name: cleanName, email: cleanEmail, password });
  setSession(session);
  return session;
}

export async function loginUser(email, password) {
  const cleanEmail = normaliseEmail(email);
  try {
    const { user } = await signInWithEmailAndPassword(auth, cleanEmail, password);
    return await loginWithFirebase(user);
  } catch (error) {
    if (!firebaseUnavailable(error)) throw friendly(error);
  }
  const session = await post("/api/auth/login", { email: cleanEmail, password });
  setSession(session);
  return session;
}

export function setSession(user) {
  write(SESSION_KEY, {
    ...user,
    email: normaliseEmail(user.email)
  });
}

export function getSession() {
  const user = read(SESSION_KEY, null);
  // Sessions from before server sign-in have no token: sign in again.
  return user?.email && user?.token ? user : null;
}

export function clearSession() {
  try {
    localStorage.removeItem(SESSION_KEY);
  } catch {
    /* ignore */
  }
}

export function authHeaders() {
  const token = getSession()?.token;
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export async function updateDisplayName(newName) {
  const session = getSession();
  const name = String(newName || "").trim();
  if (!session || !name) return session;

  if (auth.currentUser) {
    try {
      await updateProfile(auth.currentUser, { displayName: name });
    } catch {
      /* the backend token below still carries the new name */
    }
  }

  const updated = await post("/api/auth/name", { name }, authHeaders());
  const merged = { ...session, ...updated };
  setSession(merged);
  return merged;
}

// Every API call through axios carries the token. If the server says the
// sign-in is no longer valid, end the session and go to the login page.
axios.interceptors.request.use((config) => {
  if (String(config.url || "").startsWith(API_BASE_URL)) {
    config.headers = { ...authHeaders(), ...(config.headers || {}) };
  }
  return config;
});

axios.interceptors.response.use(
  (response) => response,
  (error) => {
    const url = String(error?.config?.url || "");
    if (
      error?.response?.status === 401 &&
      url.startsWith(API_BASE_URL) &&
      !url.includes("/api/auth/")
    ) {
      clearSession();
      if (!window.location.pathname.startsWith("/login")) {
        window.location.assign("/login");
      }
    }
    return Promise.reject(error);
  }
);
