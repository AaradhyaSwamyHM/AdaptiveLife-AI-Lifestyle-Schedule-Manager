import { initializeApp, type FirebaseApp } from 'firebase/app';
import {
  EmailAuthProvider,
  GoogleAuthProvider,
  browserLocalPersistence,
  createUserWithEmailAndPassword,
  deleteUser,
  getAuth,
  onAuthStateChanged,
  reauthenticateWithCredential,
  sendPasswordResetEmail,
  setPersistence,
  signInWithEmailAndPassword,
  signInWithPopup,
  signOut,
  updateProfile,
  type Auth,
  type User,
} from 'firebase/auth';

const firebaseConfig = {
  apiKey: (import.meta.env.VITE_FIREBASE_API_KEY || '').trim(),
  authDomain: (import.meta.env.VITE_FIREBASE_AUTH_DOMAIN || '').trim(),
  projectId: (import.meta.env.VITE_FIREBASE_PROJECT_ID || '').trim(),
  storageBucket: (import.meta.env.VITE_FIREBASE_STORAGE_BUCKET || '').trim(),
  messagingSenderId: (import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID || '').trim(),
  appId: (import.meta.env.VITE_FIREBASE_APP_ID || '').trim(),
};

export const isFirebaseConfigured = Boolean(
  firebaseConfig.apiKey && firebaseConfig.authDomain && firebaseConfig.projectId && firebaseConfig.appId
);

let appInstance: FirebaseApp | null = null;
let authInstance: Auth | null = null;
let persistenceReady: Promise<void> | null = null;

export function getFirebaseAuth(): Auth | null {
  if (!isFirebaseConfigured) return null;
  if (!appInstance) {
    appInstance = initializeApp(firebaseConfig);
    authInstance = getAuth(appInstance);
    // Keep user signed in across browser/tab closes. Logout only happens on explicit sign out or device screen lock.
    persistenceReady = setPersistence(authInstance, browserLocalPersistence).catch(() => {
      // ignore persistence errors in restricted environments
    });
  }
  return authInstance;
}

async function ensureReady(): Promise<Auth> {
  const auth = getFirebaseAuth();
  if (!auth) {
    throw new Error('Firebase Authentication is not configured yet.');
  }
  if (persistenceReady) await persistenceReady;
  return auth;
}

export async function firebaseSignIn(email: string, password: string): Promise<{ token: string; user: User }> {
  const auth = await ensureReady();
  const cred = await signInWithEmailAndPassword(auth, email.trim(), password);
  const token = await cred.user.getIdToken();
  return { token, user: cred.user };
}

export async function firebaseRegister(
  email: string,
  password: string,
  fullName: string
): Promise<{ token: string; user: User }> {
  const auth = await ensureReady();
  const cred = await createUserWithEmailAndPassword(auth, email.trim(), password);
  if (fullName.trim()) {
    await updateProfile(cred.user, { displayName: fullName.trim() }).catch(() => {});
  }
  const token = await cred.user.getIdToken(true);
  return { token, user: cred.user };
}

export async function firebaseSignInWithGoogle(): Promise<{ token: string; user: User }> {
  const auth = await ensureReady();
  const provider = new GoogleAuthProvider();
  provider.setCustomParameters({ prompt: 'select_account' });
  const cred = await signInWithPopup(auth, provider);
  const token = await cred.user.getIdToken();
  return { token, user: cred.user };
}

export async function firebaseResetPassword(email: string): Promise<void> {
  const auth = await ensureReady();
  await sendPasswordResetEmail(auth, email.trim());
}

export async function firebaseSignOut(): Promise<void> {
  const auth = getFirebaseAuth();
  if (!auth) return;
  await signOut(auth).catch(() => {});
}

export async function firebaseReauthenticate(password: string): Promise<void> {
  const auth = await ensureReady();
  const user = auth.currentUser;
  if (!user || !user.email) {
    throw new Error('No signed-in Firebase email account found.');
  }
  const cred = EmailAuthProvider.credential(user.email, password);
  await reauthenticateWithCredential(user, cred);
}

export async function firebaseDeleteCurrentUser(): Promise<void> {
  const auth = getFirebaseAuth();
  if (!auth || !auth.currentUser) return;
  await deleteUser(auth.currentUser);
}

export async function getFreshFirebaseIdToken(): Promise<string | null> {
  const auth = getFirebaseAuth();
  if (!auth || !auth.currentUser) return null;
  try {
    return await auth.currentUser.getIdToken();
  } catch {
    return null;
  }
}

export function subscribeFirebaseAuth(callback: (user: User | null) => void): () => void {
  const auth = getFirebaseAuth();
  if (!auth) return () => {};
  return onAuthStateChanged(auth, callback);
}
