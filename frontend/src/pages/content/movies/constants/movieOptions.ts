import type {SelectOption} from "@/api/movie/types";

export const MOVIE_FILTER_OPTION_TYPE = {
    ACTOR: "actor",
    TAG: "tag",
    DIRECTOR: "director",
    MAKER: "maker",
    SERIES: "series",
} as const;

export type MovieFilterOptionType = typeof MOVIE_FILTER_OPTION_TYPE[keyof typeof MOVIE_FILTER_OPTION_TYPE];

export const MOVIE_STORAGE_STATUS_OPTIONS: SelectOption[] = [
    {value: "not_stored", label: "未存储"},
    {value: "storing", label: "入库中"},
    {value: "stored", label: "已存储"},
];

export const MOVIE_MAGNET_TYPE_OPTIONS: SelectOption[] = [
    {value: "chinese_sub", label: "有中字磁力"},
    {value: "cracked", label: "有破解磁力"},
    {value: "ltx", label: "LTX破解"},
    {value: "both", label: "两者都有"},
];

export const MOVIE_SCRAPING_STATUS_OPTIONS: SelectOption[] = [
    {value: "scraped", label: "已有元数据"},
    {value: "not_scraped", label: "无元数据"},
];

export const JELLYFIN_WATCH_STATUS_OPTIONS: SelectOption[] = [
    {value: "played", label: "已观看"},
    {value: "unplayed", label: "未观看"},
    {value: "in_progress", label: "未看完"},
    {value: "not_in_library", label: "未入 Jellyfin 库"},
];
