export interface ApiErrorDetail {
  field?: string;
  message: string;
}

export interface ApiErrorBody {
  code: string;
  message: string;
  details?: ApiErrorDetail[];
  request_id?: string;
}

export interface ApiErrorEnvelope {
  error: ApiErrorBody;
}

export type UserRole = "listener" | "artist" | "admin";

export interface UserPreferences {
  audio_quality: "auto" | "low" | "medium" | "high";
  explicit: boolean;
  autoplay: boolean;
}

export interface UserMe {
  id: string;
  email: string;
  display_name: string;
  role: UserRole;
  preferences: UserPreferences;
  artist_id: string | null;
}

export interface AuthTokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
  user: UserMe;
}

export interface LoginRequest {
  email: string;
  password: string;
}

export interface RegisterRequest {
  email: string;
  password: string;
  display_name: string;
}
