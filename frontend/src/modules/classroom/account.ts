import { clearDrafts } from './drafts';

export const SESSION_EXPIRED = 'classroom.expired';
const ACCOUNT_CHANGED = 'classroom.changed';

function accountChannel() {
  try {
    return new BroadcastChannel(ACCOUNT_CHANGED);
  } catch {
    return null;
  }
}

export function notifyAccountChange() {
  clearDrafts();
  // Send no account identifier, credential or student work.
  const channel = accountChannel();
  if (channel) {
    channel.postMessage('refresh');
    channel.close();
  } else {
    try {
      localStorage.setItem(ACCOUNT_CHANGED, 'refresh');
      localStorage.removeItem(ACCOUNT_CHANGED);
    } catch {
      // The browser may also disable shared storage.
    }
  }
}

// Stay subscribed when this tab leaves the shelf for an original course.
// Clear only classroom drafts, without navigating the original course away.
export function watchAccountChange(reset: () => void) {
  const changed = () => {
    clearDrafts();
    reset();
    window.dispatchEvent(new Event(SESSION_EXPIRED));
  };
  const storage = (event: StorageEvent) => {
    if (event.key === ACCOUNT_CHANGED && event.newValue === 'refresh') changed();
  };
  const channel = accountChannel();
  channel?.addEventListener('message', changed);
  window.addEventListener('storage', storage);
  return () => {
    channel?.close();
    window.removeEventListener('storage', storage);
  };
}
