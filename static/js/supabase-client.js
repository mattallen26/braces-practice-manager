/**
 * Supabase Client with Auth0 JWT Integration
 * This script initializes the Supabase client using the JWT token from the backend
 */

class SupabaseClientManager {
    constructor() {
        this.supabase = null;
        this.isInitialized = false;
    }

    async initialize() {
        if (this.isInitialized) {
            return this.supabase;
        }

        try {
            // Get Supabase JWT token from backend
            const response = await fetch('/api/supabase-token');
            const data = await response.json();

            if (data.success) {
                // Import Supabase client dynamically
                const { createClient } = await import('https://cdn.skypack.dev/@supabase/supabase-js@2');
                
                // Initialize Supabase client with JWT token
                this.supabase = createClient(data.supabase_url, data.token, {
                    auth: {
                        autoRefreshToken: false,
                        persistSession: false
                    }
                });

                this.isInitialized = true;
                console.log('Supabase client initialized with JWT token');
                
                return this.supabase;
            } else {
                throw new Error(data.error || 'Failed to get Supabase token');
            }
        } catch (error) {
            console.error('Error initializing Supabase client:', error);
            throw error;
        }
    }

    async getClient() {
        if (!this.isInitialized) {
            await this.initialize();
        }
        return this.supabase;
    }

    // Helper methods for common operations
    async query(table, options = {}) {
        const client = await this.getClient();
        let query = client.from(table);

        // Apply filters
        if (options.eq) {
            Object.entries(options.eq).forEach(([key, value]) => {
                query = query.eq(key, value);
            });
        }

        if (options.select) {
            query = query.select(options.select);
        }

        if (options.order) {
            query = query.order(options.order.column, { ascending: options.order.ascending !== false });
        }

        if (options.limit) {
            query = query.limit(options.limit);
        }

        const { data, error } = await query;
        
        if (error) {
            throw error;
        }

        return data;
    }

    async insert(table, data) {
        const client = await this.getClient();
        const { data: result, error } = await client.from(table).insert(data);
        
        if (error) {
            throw error;
        }

        return result;
    }

    async update(table, data, filter) {
        const client = await this.getClient();
        let query = client.from(table).update(data);

        // Apply filters
        if (filter.eq) {
            Object.entries(filter.eq).forEach(([key, value]) => {
                query = query.eq(key, value);
            });
        }

        const { data: result, error } = await query;
        
        if (error) {
            throw error;
        }

        return result;
    }

    async delete(table, filter) {
        const client = await this.getClient();
        let query = client.from(table).delete();

        // Apply filters
        if (filter.eq) {
            Object.entries(filter.eq).forEach(([key, value]) => {
                query = query.eq(key, value);
            });
        }

        const { data: result, error } = await query;
        
        if (error) {
            throw error;
        }

        return result;
    }
}

// Global instance
window.supabaseClient = new SupabaseClientManager();

// Example usage:
/*
// Initialize and use
(async () => {
    try {
        const supabase = await window.supabaseClient.getClient();
        
        // Query patients
        const patients = await window.supabaseClient.query('patients', {
            select: 'id, first_name, last_name, email',
            order: { column: 'last_name', ascending: true },
            limit: 10
        });
        
        console.log('Patients:', patients);
        
        // Insert new patient
        const newPatient = await window.supabaseClient.insert('patients', {
            first_name: 'John',
            last_name: 'Doe',
            email: 'john.doe@example.com'
        });
        
        console.log('New patient:', newPatient);
        
    } catch (error) {
        console.error('Supabase operation failed:', error);
    }
})();
*/
