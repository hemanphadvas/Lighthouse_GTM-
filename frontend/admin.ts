import { Component, signal, ViewEncapsulation } from '@angular/core';

interface CustomerProject {
  id: string;
  name: string;
  updated: string;
  demo: boolean;
  revision: number;
}
interface Customer {
  email: string;
  joined: string;
  last_login: string | null;
  active: boolean;
  projects: CustomerProject[];
}
interface CustomerSummary {
  generated_at: string;
  totals: { users: number; logged_in: number; active_last_7_days: number; projects: number };
  users: Customer[];
  users_truncated: boolean;
  recent_activity: { email: string; project: string; action: string; revision: number; created: string }[];
}

@Component({
  selector: 'gtm-admin',
  templateUrl: './admin.html',
  styleUrl: './admin.css',
  encapsulation: ViewEncapsulation.ShadowDom,
})
export class AdminDashboard {
  readonly checking = signal(true);
  readonly authenticated = signal(false);
  readonly busy = signal(false);
  readonly error = signal('');
  readonly password = signal('');
  readonly summary = signal<CustomerSummary | null>(null);

  constructor() { void this.checkSession(); }

  private csrfToken(): string {
    return document.cookie.match(/(?:^|; *)csrftoken=([^;]+)/)?.[1] ?? '';
  }

  private async checkSession() {
    try {
      const response = await fetch('/api/admin/session/');
      if (response.ok) {
        this.authenticated.set(true);
        await this.loadSummary();
      } else if (response.status !== 401) {
        const result = await response.json().catch(() => ({}));
        this.error.set(result.error || `Could not check admin access (${response.status}).`);
      }
    } catch {
      this.error.set('Could not reach Lighthouse GTM. Check that the local app is running.');
    } finally {
      this.checking.set(false);
    }
  }

  async signIn(event: SubmitEvent) {
    event.preventDefault();
    if (this.busy() || !this.password()) return;
    this.busy.set(true);
    this.error.set('');
    try {
      const response = await fetch('/api/admin/login/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': this.csrfToken() },
        body: JSON.stringify({ password: this.password() }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) {
        this.error.set(result.error || 'Admin sign-in failed.');
        return;
      }
      this.password.set('');
      this.authenticated.set(true);
      await this.loadSummary();
    } catch {
      this.error.set('Could not reach Lighthouse GTM. Try again.');
    } finally {
      this.busy.set(false);
    }
  }

  async loadSummary() {
    this.busy.set(true);
    this.error.set('');
    try {
      const response = await fetch('/api/admin/summary/');
      const result = await response.json().catch(() => ({}));
      if (response.status === 401) {
        this.authenticated.set(false);
        this.summary.set(null);
        return;
      }
      if (!response.ok) {
        this.error.set(result.error || `Could not load customer details (${response.status}).`);
        return;
      }
      this.summary.set(result as CustomerSummary);
    } catch {
      this.error.set('Could not load customer details. Try refreshing.');
    } finally {
      this.busy.set(false);
    }
  }

  async signOut() {
    this.busy.set(true);
    try {
      await fetch('/api/admin/logout/', {
        method: 'POST',
        headers: { 'X-CSRFToken': this.csrfToken() },
      });
    } finally {
      this.authenticated.set(false);
      this.summary.set(null);
      this.busy.set(false);
    }
  }

  date(value: string | null): string {
    return value ? new Date(value).toLocaleString() : 'Never';
  }
}
