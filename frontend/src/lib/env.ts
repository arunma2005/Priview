/** Runtime environment configuration for Priview frontend. */

export const env = {
  apiBaseUrl:
    import.meta.env.VITE_API_BASE_URL?.trim() || "http://localhost:8000/api/v1",
  supabaseUrl: import.meta.env.VITE_SUPABASE_URL?.trim() || "",
  supabaseAnonKey: import.meta.env.VITE_SUPABASE_ANON_KEY?.trim() || "",
  get isSupabaseConfigured(): boolean {
    return Boolean(this.supabaseUrl && this.supabaseAnonKey);
  },
};
