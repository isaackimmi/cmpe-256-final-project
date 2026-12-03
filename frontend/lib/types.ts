export interface Destination {
  canonical_name?: string | null;
  canonical_metro_label?: string | null;
  matched_alias?: string | null;
  country?: string | null;
  id: string;
  name: string;
}

export interface Place {
  category?: string | null;
  locality?: string | null;
  id: string;
  name: string;
  tripworld_region_id: string;
  lng: number;
  lat: number;
}

export interface Bounds {
  west: number;
  east: number;
  north: number;
  south: number;
}

export interface SearchPage<T> {
  items: T[];
  next_offset: number | null;
}

export interface RecommendationRequest {
  dest_month?: number;
  home_region_id?: string;
  visited_place_ids: string[];
  tripworld_region_id: string;
  bounds?: Bounds;
  session_id?: string;
  accepted_context?: string;
}

export interface Recommendation extends Place {
  rank: number;
  explanation: string;
}

export interface RecommendationResponse {
  results: Recommendation[];
  model_version: string;
}

export type Vote = "like" | "dislike";
export interface FeedbackRequest extends RecommendationRequest {
  session_id: string;
  current_place_ids: string[];
  feedback: { place_id: string; vote: Vote }[];
}
export interface FeedbackResponse extends RecommendationResponse {
  accepted_context: string;
  added_place_ids: string[];
  removed_place_ids: string[];
  update_summary: string;
}
