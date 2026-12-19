import { initializeApp } from 'firebase/app';
import { getAuth, onAuthStateChanged, signInWithEmailAndPassword, signOut } from 'firebase/auth';

// Cấu hình công khai Firebase Web App của project su-stu (chỉ dùng để đăng nhập Email + Mật khẩu).
const config = {
  apiKey: import.meta.env.VITE_FIREBASE_API_KEY || 'AIzaSyCthzbvHuQBKWLLfJ2BxtFvzxafgxgwsjs',
  authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN || 'su-stu.firebaseapp.com',
  projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID || 'su-stu',
  appId: import.meta.env.VITE_FIREBASE_APP_ID || '1:915062767315:web:032e246a77653ca4361e26',
};

const isLocal = ['127.0.0.1', 'localhost', '::1'].includes(location.hostname);
export const authEnabled = !isLocal || import.meta.env.VITE_REQUIRE_AUTH === '1';

let authInstance = null;
function auth() {
  if (!authInstance) authInstance = getAuth(initializeApp(config));
  return authInstance;
}

export function watchAuth(cb) {
  if (!authEnabled) {
    cb({ local: true });
    return () => {};
  }
  return onAuthStateChanged(auth(), cb);
}

export async function signIn(email, password) {
  // Chỉ hỗ trợ đăng nhập bằng Email + Mật khẩu, khóa hoàn toàn tạo tài khoản mới.
  return signInWithEmailAndPassword(auth(), email.trim(), password);
}

export async function signOutUser() {
  if (authEnabled) await signOut(auth());
}

export async function getToken() {
  if (!authEnabled) return '';
  const user = auth().currentUser;
  return user ? user.getIdToken() : '';
}
