export const MOVIE_FILTER_FIELD = {
    ACTORS: "actors",
    TAGS: "tags",
    DIRECTOR: "director",
    MAKER: "maker",
    SERIES: "series",
    STORAGE_STATUS: "storageStatus",
    MAGNET_TYPE: "magnetType",
    SCRAPING_STATUS: "scrapingStatus",
    JELLYFIN_WATCH_STATUS: "jellyfinWatchStatus",
    RATING_MIN: "ratingMin",
    RATING_MAX: "ratingMax",
    ACTORS_COUNT_MIN: "actorsCountMin",
    ACTORS_COUNT_MAX: "actorsCountMax",
    RELEASE_DATE_FROM: "releaseDateFrom",
    RELEASE_DATE_TO: "releaseDateTo",
    CREATED_AT_FROM: "createdAtFrom",
    CREATED_AT_TO: "createdAtTo",
    JELLYFIN_LAST_PLAYED_FROM: "jellyfinLastPlayedFrom",
    JELLYFIN_LAST_PLAYED_TO: "jellyfinLastPlayedTo",
    SORT_BY: "sortBy",
} as const;

export const MOVIE_FILTER_CONFIG_ITEMS = [
    {key: "actors" as const, label: "演员筛选", defaultOrder: 0},
    {key: "actorsNot" as const, label: "排除演员", defaultOrder: 1},
    {key: "tags" as const, label: "标签筛选", defaultOrder: 2},
    {key: "tagsNot" as const, label: "排除标签", defaultOrder: 3},
    {key: "director" as const, label: "导演筛选", defaultOrder: 4},
    {key: "directorNot" as const, label: "排除导演", defaultOrder: 5},
    {key: "maker" as const, label: "片商筛选", defaultOrder: 6},
    {key: "makerNot" as const, label: "排除片商", defaultOrder: 7},
    {key: "series" as const, label: "系列筛选", defaultOrder: 8},
    {key: "seriesNot" as const, label: "排除系列", defaultOrder: 9},
    {key: "storageStatus" as const, label: "存储状态", defaultOrder: 10},
    {key: "ratingMin" as const, label: "最低评分", defaultOrder: 12},
    {key: "ratingMax" as const, label: "最高评分", defaultOrder: 13},
    {key: "actorsCountMin" as const, label: "最少演员", defaultOrder: 14},
    {key: "actorsCountMax" as const, label: "最多演员", defaultOrder: 15},
    {key: "releaseDateFrom" as const, label: "发行开始日期", defaultOrder: 16},
    {key: "releaseDateTo" as const, label: "发行结束日期", defaultOrder: 17},
    {key: "createdAtFrom" as const, label: "入库开始日期", defaultOrder: 18},
    {key: "createdAtTo" as const, label: "入库结束日期", defaultOrder: 19},
    {key: "sortBy" as const, label: "排序", defaultOrder: 20},
    {key: "jellyfinLastPlayedFrom" as const, label: "最近观看开始", defaultOrder: 22},
    {key: "jellyfinLastPlayedTo" as const, label: "最近观看结束", defaultOrder: 23},
    {key: "scrapingStatus" as const, label: "刮削状态", defaultOrder: 24},
    {key: "jellyfinWatchStatus" as const, label: "Jellyfin 观看状态", defaultOrder: 25},
    {key: "jellyfinLibraryId" as const, label: "影视库筛选", defaultOrder: 27},
    {key: "magnetType" as const, label: "磁力类型", defaultOrder: 26},
];

export const PINNED_MOVIE_FILTER_KEYS = [
    "scrapingStatus",
    "jellyfinWatchStatus",
    "magnetType",
] as const;

const PINNED_MOVIE_FILTER_KEY_SET = new Set<string>(PINNED_MOVIE_FILTER_KEYS);
const PINNED_MOVIE_FILTER_ORDER = new Map<string, number>(
    PINNED_MOVIE_FILTER_KEYS.map((key, index) => [key, index]),
);

export function isPinnedMovieFilterField(key: string): boolean {
    return PINNED_MOVIE_FILTER_KEY_SET.has(key);
}

export function sortMovieFilterConfigItems<T extends {key: string; defaultOrder: number}>(
    items: T[],
    config?: object,
): T[] {
    const configuredOrder = (key: string): number | undefined => {
        const entry = (config as Record<string, {order?: number} | undefined> | undefined)?.[key];
        return typeof entry?.order === "number" ? entry.order : undefined;
    };
    const regular = items
        .filter((item) => !isPinnedMovieFilterField(item.key))
        .sort((left, right) => {
            const leftOrder = configuredOrder(left.key) ?? left.defaultOrder;
            const rightOrder = configuredOrder(right.key) ?? right.defaultOrder;
            if (leftOrder !== rightOrder) return leftOrder - rightOrder;
            return left.defaultOrder - right.defaultOrder;
        });
    const pinned = items
        .filter((item) => isPinnedMovieFilterField(item.key))
        .sort((left, right) => (
            (PINNED_MOVIE_FILTER_ORDER.get(left.key) ?? 0)
            - (PINNED_MOVIE_FILTER_ORDER.get(right.key) ?? 0)
        ));
    return [...regular, ...pinned];
}
