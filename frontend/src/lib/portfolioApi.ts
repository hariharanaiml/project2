import { apiClient } from "@/lib/api";
import type {
  PortfolioUpdateRequest,
  PrivatePortfolioResponse,
  PublicPortfolioView,
  ShareLinkCreateRequest,
  ShareLinkCreatedResponse,
  ShareLinkPublic,
} from "@/types/portfolio";

export function fetchMyPortfolio(): Promise<PrivatePortfolioResponse> {
  return apiClient<PrivatePortfolioResponse>("/api/v1/portfolio");
}

export function updateMyPortfolio(payload: PortfolioUpdateRequest): Promise<PrivatePortfolioResponse> {
  return apiClient<PrivatePortfolioResponse>("/api/v1/portfolio", {
    method: "PUT",
    body: payload,
  });
}

export function syncMyPortfolio(): Promise<PrivatePortfolioResponse> {
  return apiClient<PrivatePortfolioResponse>("/api/v1/portfolio/sync", {
    method: "POST",
  });
}

export function fetchShareLinks(): Promise<ShareLinkPublic[]> {
  return apiClient<ShareLinkPublic[]>("/api/v1/portfolio/share-links");
}

export function createShareLink(payload: ShareLinkCreateRequest): Promise<ShareLinkCreatedResponse> {
  return apiClient<ShareLinkCreatedResponse>("/api/v1/portfolio/share-links", {
    method: "POST",
    body: payload,
  });
}

export function revokeShareLink(linkId: string): Promise<ShareLinkPublic> {
  return apiClient<ShareLinkPublic>(`/api/v1/portfolio/share-links/${linkId}`, {
    method: "DELETE",
  });
}

export function fetchPublicPortfolio(shareToken: string): Promise<PublicPortfolioView> {
  return apiClient<PublicPortfolioView>(`/api/v1/public/portfolios/${encodeURIComponent(shareToken)}`, {
    token: null,
  });
}
