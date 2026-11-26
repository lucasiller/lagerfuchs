// Stammdaten-Abfragen, die mehrere Seiten gemeinsam nutzen (Filter, Formulare).
import { useQuery } from '@tanstack/react-query';
import { api } from '../api/client';
import type { AppSettings, Category, Manufacturer, Site, StorageLocation } from '../api/types';

export function useSites(includeInactive = false) {
  return useQuery({
    queryKey: ['sites', includeInactive],
    queryFn: () => api<Site[]>('/sites', { params: { include_inactive: includeInactive } }),
  });
}

export function useStorageLocations(includeInactive = false) {
  return useQuery({
    queryKey: ['storage-locations', includeInactive],
    queryFn: () => api<StorageLocation[]>('/storage-locations', { params: { include_inactive: includeInactive } }),
  });
}

export function useCategories(includeInactive = false) {
  return useQuery({
    queryKey: ['categories', includeInactive],
    queryFn: () => api<Category[]>('/categories', { params: { include_inactive: includeInactive } }),
  });
}

export function useManufacturers() {
  return useQuery({
    queryKey: ['manufacturers'],
    queryFn: () => api<Manufacturer[]>('/manufacturers'),
  });
}

/** Zentrale Einstellungen (Etiketten, P-touch) – gepflegt unter Einstellungen. */
export function useAppSettings() {
  return useQuery({ queryKey: ['settings'], queryFn: () => api<AppSettings>('/settings'), staleTime: 60_000 });
}
