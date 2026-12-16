/** Shapes returned by the Groups API (the parts the web app uses). */

export interface User {
  id: string;
  email: string;
  name: string;
  created_at: string;
  last_login_at: string | null;
  is_admin: boolean;
}

export type Role = 'owner' | 'user';

export interface AccountSummary {
  id: string;
  name: string;
  status: 'active' | 'suspended';
  role: Role;
}

export interface Session {
  user: User;
  csrf_token: string;
  accounts: AccountSummary[];
  account: AccountSummary | null;
}

export interface AuthStatus {
  setup_required: boolean;
  /** Behind StudioHub: no setup or login screens here. */
  hub?: boolean;
  user: Session | null;
}

/** Someone on the staff who can open this account. */
export interface Member {
  id: string;
  email: string;
  name: string;
  role: Role;
  created_at: string;
  last_login_at: string | null;
  /** False for someone StudioHub no longer gives Groups: their records keep their name. */
  active?: boolean;
}

export interface AdminAccount {
  id: string;
  name: string;
  status: 'active' | 'suspended';
  created_at: string;
  owners: string[];
  logins: number;
  groups: number;
  bytes: number;
}

export interface ApiKey {
  id: string;
  name: string;
  prefix: string;
  scopes: string[];
  created_at: string;
  last_used_at: string | null;
}

export interface GeneralSettings {
  timezone: string;
  currency: string;
  week_starts: number;
  date_format: '' | 'dmy' | 'mdy' | 'ymd';
}

export interface AccountSettings {
  general: GeneralSettings;
  role_names: Record<Role, string>;
  /** Fields StudioHub looks after, with where in the hub to change each. */
  locked: Record<string, string>;
}

export interface SmtpSettings {
  host: string;
  port: number;
  username: string;
  security: 'starttls' | 'tls' | 'none';
  from_name: string;
  from_email: string;
  password_set: boolean;
  configured: boolean;
  /** Behind StudioHub: whether the hub sends Groups' own email, and from what address. */
  hub: { through_hub: boolean; change_url: string; from_name: string; from_email: string };
}


export interface FileStorage {
  endpoint: string; bucket: string; region: string; access_key: string; secret_set: boolean; configured: boolean; by_server: boolean;
}

export type Access = 'public' | 'private' | 'paid';
export type Visibility = 'visible' | 'hidden';
export type NotifyLevel = 'all' | 'highlights' | 'off';

/** A group, as the staff app sees it. */
export interface Group {
  id: string; name: string; slug: string; description: string; about: string;
  access: Access; visibility: Visibility;
  who_can_post: 'members' | 'hosts'; who_can_comment: 'members' | 'nobody'; join_mode: 'open' | 'approval';
  hold_new_posts: boolean; hold_count: number; adult_only: boolean; default_notify: NotifyLevel; course_url: string;
  rules: string[]; products: Array<{ id: string; name: string }>; bookings_types: string[];
  cover: string; in_words: string; url: string; people: number; waiting: number; reports: number;
  suspended: boolean; suspended_why: string;
  created_at: string; updated_at: string;
}

export interface CommunitySettings { accent: string; logo_url: string; support_email: string; terms_url: string; newsletter: string; url: string }
export interface MembersConnection { url: string; key_set: boolean; configured: boolean; hub: boolean }
export interface HistoryItem { id: string; action: string; changes: Record<string, [unknown, unknown]>; user_name: string; at: string }

export interface Report {
  id: string; reason: string; note: string; escalated: boolean; status: 'open' | 'removed' | 'dismissed';
  created_at: string; resolved_at: string | null; target_type: 'post' | 'comment'; target_id: string; reporter: string;
  group: { id: string; name: string; suspended: boolean } | null;
  item: { author: string; body: string; status: string } | null;
  post: { author: string; body: string; status: string; url: string } | null;
  thread: Array<{ id: string; author: string; body: string; status: string; at: string }>;
}
