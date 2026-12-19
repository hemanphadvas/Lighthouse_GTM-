import { Dashboard } from './dashboard';
import { AdminDashboard } from './admin';
import { Component, signal } from '@angular/core';
import { bootstrapApplication } from '@angular/platform-browser';

@Component({ imports: [Dashboard, AdminDashboard], selector: 'gtm-root', templateUrl: './auth.html' })
class Auth {
  readonly signup = location.pathname === '/signup/';
  readonly admin = location.pathname === '/admin/';
  readonly account = location.pathname === '/app/';
  readonly busy = signal(true);
  readonly error = signal('');
  readonly email = signal('');
  readonly visible = signal(false);

  constructor() {
    window.addEventListener('pageshow', e => { if (e.persisted) location.reload(); });
    if (!this.admin) void this.request('session');
  }

  submit(event: SubmitEvent) {
    event.preventDefault();
    if (this.busy()) return;
    const fields = new FormData(event.target as HTMLFormElement);
    void this.request(this.signup ? 'signup' : 'login', Object.fromEntries(fields));
  }

  async request(action: string, body: object = {}) {
    this.busy.set(true);
    this.error.set('');
    try {
      const check = action === 'session';
      const token = document.cookie.match(/(?:^|; *)csrftoken=([^;]+)/)?.[1] ?? '';
      const response = await fetch('/api/' + action + '/', check ? {} : {
        method: 'POST', headers: {'Content-Type':'application/json', 'X-CSRFToken':token},
        body: JSON.stringify(body)
      });
      const result = await response.json().catch(() => ({
        error: `Server error (${response.status}). Open /healthz/ to check the setup.`
      }));
      if (check && response.status === 401) {
        if (this.account) location.replace('/login/');
      } else if (!response.ok) {
        this.error.set(result.error || 'Please try again.');
      } else if (action === 'logout') {
        location.replace('/login/');
      } else if (!this.account) {
        location.replace('/app/');
      } else {
        this.email.set(result.email);
      }
    } catch {
      this.error.set('Could not reach Lighthouse GTM. Refresh and try again.');
    } finally {
      this.busy.set(false);
    }
  }
}

bootstrapApplication(Auth);
