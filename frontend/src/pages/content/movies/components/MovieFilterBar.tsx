import React from "react";
import JellyfinLibrarySelect from "@/components/common/JellyfinLibrarySelect";
import {Input, Select, InputNumber, DatePicker, Button, Space} from "antd";
import {SearchOutlined, ReloadOutlined, SettingOutlined} from "@ant-design/icons";
import type {MovieFilters} from "../hooks/useMovieFilters";
import type {MovieFilterConfig, MovieFilterField} from "@/api/movie/types";
import {
    JELLYFIN_WATCH_STATUS_OPTIONS,
    MOVIE_FILTER_CONFIG_ITEMS,
    MOVIE_MAGNET_TYPE_OPTIONS,
    MOVIE_SCRAPING_STATUS_OPTIONS,
    sortMovieFilterConfigItems,
} from "../constants";
import styles from "../MovieListPage.module.less";

// Date picker keys that are rendered as paired groups
const DATE_PICKER_GROUPS: MovieFilterField[][] = [
    ["releaseDateFrom", "releaseDateTo"],
    ["createdAtFrom", "createdAtTo"],
    ["jellyfinLastPlayedFrom", "jellyfinLastPlayedTo"],
];

export interface MovieFilterBarProps {
    filters: Omit<MovieFilters, "requestParams">;
    sort: {
        sortBy: string;
        sortOrder: number;
        onChange: (field: string, order: number) => void;
    };
    filterConfig: MovieFilterConfig;
    onSearch: () => void;
    onReset: () => void;
    onConfigClick?: () => void;
}

export default function MovieFilterBar({filters, sort, filterConfig, onSearch, onReset, onConfigClick}: MovieFilterBarProps) {
    const {
        form, patchForm,
        taskOptions, actorOptions, tagOptions, directorOptions, makerOptions, seriesOptions,
        filtersLoading,
    } = filters;

    const {search, selectedTask, selectedActors, selectedActorsNot, selectedTags, selectedTagsNot,
        selectedDirectors, selectedDirectorsNot, selectedMakers, selectedMakersNot,
        selectedSeries, selectedSeriesNot, storageStatus, magnetType, scrapingStatus, jellyfinWatchStatus,
        ratingMin, ratingMax, actorsCountMin, actorsCountMax,
        releaseDateFrom, releaseDateTo, createdAtFrom, createdAtTo,
        jellyfinLastPlayedFrom, jellyfinLastPlayedTo,
    } = form;

    const {sortBy, sortOrder, onChange: onSortChange} = sort;

    const tagSelectProps = {loading: filtersLoading, maxTagCount: "responsive" as const, allowClear: true, mode: "tags" as const, style: {width: 200}};

    // Build render map for all filter controls
    const filterRenderers: Record<string, React.ReactNode> = {
        actors: <Select {...tagSelectProps} placeholder="筛选演员" value={selectedActors} onChange={(v) => patchForm({selectedActors: v})} options={actorOptions} />,
        actorsNot: <Select {...tagSelectProps} placeholder="排除演员" value={selectedActorsNot} onChange={(v) => patchForm({selectedActorsNot: v})} options={actorOptions} />,
        tags: <Select {...tagSelectProps} placeholder="筛选标签" value={selectedTags} onChange={(v) => patchForm({selectedTags: v})} options={tagOptions} />,
        tagsNot: <Select {...tagSelectProps} placeholder="排除标签" value={selectedTagsNot} onChange={(v) => patchForm({selectedTagsNot: v})} options={tagOptions} />,
        director: <Select {...tagSelectProps} placeholder="筛选导演" value={selectedDirectors} onChange={(v) => patchForm({selectedDirectors: v})} options={directorOptions} />,
        directorNot: <Select {...tagSelectProps} placeholder="排除导演" value={selectedDirectorsNot} onChange={(v) => patchForm({selectedDirectorsNot: v})} options={directorOptions} />,
        maker: <Select {...tagSelectProps} placeholder="筛选片商" value={selectedMakers} onChange={(v) => patchForm({selectedMakers: v})} options={makerOptions} />,
        makerNot: <Select {...tagSelectProps} placeholder="排除片商" value={selectedMakersNot} onChange={(v) => patchForm({selectedMakersNot: v})} options={makerOptions} />,
        series: <Select {...tagSelectProps} placeholder="筛选系列" value={selectedSeries} onChange={(v) => patchForm({selectedSeries: v})} options={seriesOptions} />,
        seriesNot: <Select {...tagSelectProps} placeholder="排除系列" value={selectedSeriesNot} onChange={(v) => patchForm({selectedSeriesNot: v})} options={seriesOptions} />,
        storageStatus: <Select className={styles.filterSelect} value={storageStatus} onChange={(v) => patchForm({storageStatus: v})} placeholder="存储状态筛选" allowClear options={[
            {value: "not_stored", label: "未存储"},
            {value: "storing", label: "入库中"},
            {value: "stored", label: "已存储"},
        ]} />,
        magnetType: <Select className={styles.filterSelect} value={magnetType} onChange={(v) => patchForm({magnetType: v})} placeholder="磁力类型筛选" allowClear options={MOVIE_MAGNET_TYPE_OPTIONS} />,
        scrapingStatus: <Select className={styles.filterSelect} value={scrapingStatus} onChange={(v) => patchForm({scrapingStatus: v})} placeholder="本地元数据筛选" allowClear options={MOVIE_SCRAPING_STATUS_OPTIONS} />,
        jellyfinLibraryId: <JellyfinLibrarySelect className={styles.filterSelect} value={form.jellyfinLibraryId} onChange={(v) => patchForm({jellyfinLibraryId: v})} />,
        jellyfinWatchStatus: <Select className={styles.filterSelect} value={jellyfinWatchStatus} onChange={(v) => patchForm({jellyfinWatchStatus: v})} placeholder="Jellyfin 观看状态筛选" allowClear options={JELLYFIN_WATCH_STATUS_OPTIONS} />,
        ratingMin: <InputNumber className={styles.filterNumber} placeholder="最低评分" min={0} max={5} step={0.1} value={ratingMin} onChange={(v) => patchForm({ratingMin: v ?? undefined})} />,
        ratingMax: <InputNumber className={styles.filterNumber} placeholder="最高评分" min={0} max={5} step={0.1} value={ratingMax} onChange={(v) => patchForm({ratingMax: v ?? undefined})} />,
        actorsCountMin: <InputNumber className={styles.filterNumber} placeholder="最少演员" min={0} value={actorsCountMin} onChange={(v) => patchForm({actorsCountMin: v ?? undefined})} />,
        actorsCountMax: <InputNumber className={styles.filterNumber} placeholder="最多演员" min={0} value={actorsCountMax} onChange={(v) => patchForm({actorsCountMax: v ?? undefined})} />,
        releaseDateFrom: <DatePicker placeholder="发行开始" value={releaseDateFrom} onChange={(v) => patchForm({releaseDateFrom: v})} className={styles.filterDate} />,
        releaseDateTo: <DatePicker placeholder="发行结束" value={releaseDateTo} onChange={(v) => patchForm({releaseDateTo: v})} className={styles.filterDate} />,
        createdAtFrom: <DatePicker placeholder="入库开始" value={createdAtFrom} onChange={(v) => patchForm({createdAtFrom: v})} className={styles.filterDate} />,
        createdAtTo: <DatePicker placeholder="入库结束" value={createdAtTo} onChange={(v) => patchForm({createdAtTo: v})} className={styles.filterDate} />,
        jellyfinLastPlayedFrom: <DatePicker placeholder="最近观看开始" value={jellyfinLastPlayedFrom} onChange={(v) => patchForm({jellyfinLastPlayedFrom: v})} className={styles.filterDate} />,
        jellyfinLastPlayedTo: <DatePicker placeholder="最近观看结束" value={jellyfinLastPlayedTo} onChange={(v) => patchForm({jellyfinLastPlayedTo: v})} className={styles.filterDate} />,
        sortBy: <Select className={styles.filterSort} value={`${sortBy}:${sortOrder}`} onChange={(v) => { const [by, order] = v.split(":"); onSortChange(by, Number(order)); }} options={[
            {value: "code:1", label: "番号 ↑"}, {value: "code:-1", label: "番号 ↓"},
            {value: "release_date:-1", label: "发行日期 ↓"}, {value: "release_date:1", label: "发行日期 ↑"},
            {value: "rating:-1", label: "评分 ↓"}, {value: "rating:1", label: "评分 ↑"},
            {value: "created_at:-1", label: "抓取时间 ↓"}, {value: "created_at:1", label: "抓取时间 ↑"},
            {value: "jellyfin_play_count:-1", label: "观看次数 ↓"}, {value: "jellyfin_play_count:1", label: "观看次数 ↑"},
        ]} />,
    };

    // Sort by config order, filter by visibility
    const sortedItems = sortMovieFilterConfigItems(MOVIE_FILTER_CONFIG_ITEMS, filterConfig)
        .filter((item) => filterConfig?.[item.key]?.visible !== false);

    const visibleKeys = new Set(sortedItems.map((item) => item.key));

    return (
        <Space vertical className={styles.filterBar} data-testid="movie-filter-bar" size={8}>
            <Space wrap size={[8, 8]} className={styles.filterControls}>
                <Select
                    className={styles.filterSearch}
                    value={selectedTask}
                    onChange={(v) => patchForm({selectedTask: v})}
                    options={taskOptions}
                    placeholder="选择任务"
                    showSearch
                    optionFilterProp="label"
                    allowClear
                />
                <Input
                    className={styles.filterKeyword}
                    placeholder="搜索番号、标题..."
                    prefix={<SearchOutlined/>}
                    value={search}
                    onChange={(e) => patchForm({search: e.target.value})}
                    onPressEnter={onSearch}
                    allowClear
                />
                {sortedItems.map((item) => {
                    const group = DATE_PICKER_GROUPS.find((keys) => keys.includes(item.key));
                    if (!group) return <React.Fragment key={item.key}>{filterRenderers[item.key]}</React.Fragment>;
                    if (item.key !== sortedItems.find((candidate) => group.includes(candidate.key))?.key) return null;
                    return <Space key={group[0]} size={4}>
                        {group.filter((key) => visibleKeys.has(key)).map((key) => <React.Fragment key={key}>{filterRenderers[key]}</React.Fragment>)}
                    </Space>;
                })}
                <Space size={6} className={styles.filterActions}>
                    <Button type="primary" icon={<SearchOutlined/>} onClick={onSearch}>搜索</Button>
                    <Button icon={<ReloadOutlined/>} onClick={onReset}>刷新</Button>
                    {onConfigClick && <Button icon={<SettingOutlined/>} onClick={onConfigClick}>配置</Button>}
                </Space>
            </Space>
        </Space>
    );
}
