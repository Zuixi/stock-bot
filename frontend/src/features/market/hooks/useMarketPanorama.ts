import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { fetchMarketPanorama } from "@/shared/api/panorama";

export function useMarketPanorama(days: number) {
  return useQuery({
    queryKey: ["market", "panorama", days],
    queryFn: () => fetchMarketPanorama(days),
    staleTime: 60_000,
    placeholderData: keepPreviousData,
  });
}
