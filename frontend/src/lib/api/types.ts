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

export type TrendingWindow = "1d" | "7d" | "30d";

export interface TrendingSongItem {
  song_id: string;
  title: string;
  duration_ms: number | null;
  valid_plays: number;
  artist_names: string[];
}

export interface TrendingResponse {
  window: TrendingWindow;
  songs: TrendingSongItem[];
}

export type AlbumType = "album" | "single" | "ep" | "compilation";

export interface DiscoveryArtistSummary {
  id: string;
  name: string;
}

export interface NewReleaseAlbum {
  id: string;
  title: string;
  album_type: AlbumType;
  release_date: string | null;
  cover_url: string | null;
  artist: DiscoveryArtistSummary;
}

export interface CursorPage<T> {
  items: T[];
  next_cursor: string | null;
}

export type SearchType = "all" | "songs" | "artists" | "albums";

export interface SongSearchHit {
  id: string;
  title: string;
  duration_ms: number | null;
  play_count: number;
  artist_names: string[];
}

export interface ArtistSearchHit {
  id: string;
  name: string;
  slug: string;
}

export interface AlbumSearchHit {
  id: string;
  title: string;
  artist_id: string;
  artist_name: string;
}

export interface SearchResponse {
  query: string;
  type: SearchType;
  limit: number;
  offset: number;
  songs: SongSearchHit[];
  artists: ArtistSearchHit[];
  albums: AlbumSearchHit[];
}

export type SongArtistRole = "primary" | "featured";

export interface SongArtistSummary {
  id: string;
  name: string;
  role: SongArtistRole;
}

export interface SongAlbumSummary {
  id: string;
  title: string;
  cover_url: string | null;
  track_number: number | null;
}

export interface SongPublicRead {
  id: string;
  title: string;
  duration_ms: number | null;
  explicit: boolean;
  genre: string | null;
  language: string | null;
  release_date: string | null;
  artists: SongArtistSummary[];
  album: SongAlbumSummary | null;
  liked: boolean;
  play_count: number;
}

export interface ArtistPublicRead {
  id: string;
  name: string;
  slug: string;
  bio: string | null;
  avatar_url: string | null;
  followers: number;
  is_followed: boolean;
  is_verified: boolean;
}

export interface ArtistTopSongsResponse {
  items: SongPublicRead[];
}

export interface AlbumSongRead {
  id: string;
  title: string;
  track_number: number | null;
  disc_number: number;
  duration_ms: number | null;
  explicit: boolean;
  artists: SongArtistSummary[];
  liked: boolean;
  play_count: number;
}

export interface AlbumPublicRead {
  id: string;
  artist_id: string;
  title: string;
  album_type: AlbumType;
  release_date: string | null;
  cover_url: string | null;
  songs: AlbumSongRead[];
}

export interface RelatedAlbumsResponse {
  items: NewReleaseAlbum[];
}

export type PlaylistVisibility = "private" | "unlisted" | "public";

export interface PlaylistRead {
  id: string;
  name: string;
  description: string | null;
  visibility: PlaylistVisibility;
  created_at: string;
  updated_at: string;
}

export interface PlaylistSongEntry {
  song_id: string;
  position: number;
  added_at: string;
}

export interface PlaylistDetailRead extends PlaylistRead {
  songs: PlaylistSongEntry[];
}

export interface PlaylistCreateRequest {
  name: string;
  description?: string | null;
  visibility?: PlaylistVisibility;
}

export interface PlaylistReplaceRequest {
  name: string;
  description: string | null;
  visibility: PlaylistVisibility;
}

export interface PlaylistSongAddRequest {
  song_id: string;
  position?: number | null;
}

export interface PlaylistSongMoveRequest {
  position: number;
}

export interface LikedSongItem {
  song_id: string;
  liked_at: string;
  liked: boolean;
}

export interface LikedSongsPage {
  items: LikedSongItem[];
  next_cursor: string | null;
}

export interface FollowedArtistItem {
  artist_id: string;
  followed_at: string;
  is_followed: boolean;
}

export interface FollowedArtistsPage {
  items: FollowedArtistItem[];
  next_cursor: string | null;
}

export type SongStatus = "UPLOADING" | "PROCESSING" | "READY" | "FAILED";

export interface UploadInitRequest {
  title?: string | null;
  album_id?: string | null;
  track_number?: number | null;
  disc_number?: number;
  explicit?: boolean;
  genre?: string | null;
  language?: string | null;
  release_date?: string | null;
  artists?: Array<{ artist_id: string; role: "primary" | "featured" }>;
  file_name: string;
  content_type: string;
  size_bytes: number;
  song_id?: string | null;
}

export interface PresignedUploadInstruction {
  method: "PUT";
  url: string;
  headers: Record<string, string>;
  expires_at: string;
}

export interface UploadInitResponse {
  song_id: string;
  version: number;
  asset_id: string;
  upload: PresignedUploadInstruction;
  status: SongStatus;
}

export interface UploadCompleteRequest {
  asset_id: string;
  sha256?: string;
}

export interface UploadCompleteResponse {
  song_id: string;
  status: SongStatus;
}

export interface UploadRetryResponse {
  song_id: string;
  asset_id: string;
  status: SongStatus;
}

export interface ArtistDashboardSong extends SongPublicRead {
  status: SongStatus;
  status_reason: string | null;
  track_number: number | null;
  disc_number: number;
  created_at: string;
  updated_at: string;
}
