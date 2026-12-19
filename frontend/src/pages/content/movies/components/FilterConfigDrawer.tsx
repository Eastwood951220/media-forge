import {useState, useCallback, useEffect, useMemo} from "react";
import {App, Drawer, List, Switch, Button, Space, Typography, Input, InputNumber, Select, DatePicker} from "antd";
import dayjs from "dayjs";
import JellyfinLibrarySelect from "@/components/common/JellyfinLibrarySelect";
import type {FilterItemConfig} from "@/api/movie";
import {updateMovieFilterConfig} from "@/api/movie";
import {
    JELLYFIN_WATCH_STATUS_OPTIONS,
    MOVIE_FILTER_CONFIG_ITEMS as filterConfigItems,
    MOVIE_MAGNET_TYPE_OPTIONS,
    MOVIE_SCRAPING_STATUS_OPTIONS,
    MOVIE_STORAGE_STATUS_OPTIONS,
    PINNED_MOVIE_FILTER_KEYS,
    isPinnedMovieFilterField,
    sortMovieFilterConfigItems,
} from "../constants";
import styles from "../MovieListPage.module.less";

interface FilterConfigDrawerProps {
    open: boolean;
    onClose: () => void;
    config: Record<string, FilterItemConfig>;
    onSave: (config: Record<string, FilterItemConfig>) => void;
}

function DefaultValueInput({filterKey, value, onChange}: {filterKey: string; value: unknown; onChange: (val: unknown) => void}) {
    if (["actors", "tags", "director", "maker", "series"].includes(filterKey)) {
        return <Input size="small" className={styles.filterConfigInput} placeholder="默认值(逗号分隔)" value={(value as string) ?? ""} onChange={(e) => onChange(e.target.value || undefined)} />;
    }
    if (["ratingMin", "ratingMax", "actorsCountMin", "actorsCountMax"].includes(filterKey)) {
        const isRating = filterKey.startsWith("rating");
        return <InputNumber size="small" className={styles.filterConfigNumber} placeholder="默认值" min={0} max={isRating ? 5 : undefined} step={isRating ? 0.1 : 1} value={value as number} onChange={(v) => onChange(v ?? undefined)} />;
    }
    if (filterKey === "storageStatus") {
        return <Select size="small" className={styles.filterConfigSelect} placeholder="默认值" allowClear value={value as string} onChange={(v) => onChange(v)} options={MOVIE_STORAGE_STATUS_OPTIONS} />;
    }
    if (filterKey === "magnetType") {
        return <Select size="small" className={styles.filterConfigSelect} placeholder="默认值" allowClear value={value as string} onChange={(v) => onChange(v)} options={MOVIE_MAGNET_TYPE_OPTIONS} />;
    }
    if (filterKey === "scrapingStatus") {
        return <Select size="small" className={styles.filterConfigSelect} placeholder="默认值" allowClear value={value as string} onChange={(v) => onChange(v)} options={MOVIE_SCRAPING_STATUS_OPTIONS} />;
    }
    if (filterKey === "jellyfinLibraryId") {
        return <JellyfinLibrarySelect size="small" className={styles.filterConfigSelect} placeholder="默认影视库" value={value as string} onChange={onChange} />;
    }
    if (filterKey === "jellyfinWatchStatus") {
        return <Select size="small" className={styles.filterConfigSelect} placeholder="默认值" allowClear value={value as string} onChange={(v) => onChange(v)} options={JELLYFIN_WATCH_STATUS_OPTIONS} />;
    }
    if (filterKey === "jellyfinLastPlayedFrom" || filterKey === "jellyfinLastPlayedTo") {
        const date = typeof value === "string" ? dayjs(value) : null;
        return <DatePicker size="small" className={styles.filterConfigInput} placeholder="默认日期" allowClear value={date?.isValid() ? date : null} onChange={(v) => onChange(v?.format("YYYY-MM-DD"))} />;
    }
    if (filterKey === "sortBy") {
        return <Select size="small" className={styles.filterConfigSortSelect} placeholder="默认排序" allowClear value={value as string} onChange={(v) => onChange(v)} options={[
            {value: "code:1", label: "番号 ↑"}, {value: "code:-1", label: "番号 ↓"},
            {value: "release_date:-1", label: "发行日期 ↓"}, {value: "rating:-1", label: "评分 ↓"},
            {value: "created_at:-1", label: "抓取时间 ↓"}, {value: "created_at:1", label: "抓取时间 ↑"},
            {value: "jellyfin_play_count:-1", label: "观看次数 ↓"}, {value: "jellyfin_play_count:1", label: "观看次数 ↑"},
        ]} />;
    }
    return null;
}

export default function FilterConfigDrawer({open, onClose, config, onSave}: FilterConfigDrawerProps) {
    const {message} = App.useApp();
    const [editingConfig, setEditingConfig] = useState<Record<string, FilterItemConfig>>({});

    useEffect(() => {
        if (open) {
            // eslint-disable-next-line react-hooks/set-state-in-effect -- Sync drawer editing state when opening with latest config.
            setEditingConfig({...config});
        }
    }, [open, config]);

    const updateEditingConfig = useCallback((key: string, partial: Partial<FilterItemConfig>) => {
        setEditingConfig((prev) => ({
            ...prev,
            [key]: {...(prev[key] ?? {visible: true, order: 0}), ...partial},
        }));
    }, []);

    const orderedFilterItems = useMemo(
        () => sortMovieFilterConfigItems(filterConfigItems, editingConfig),
        [editingConfig],
    );
    const movableFilterItems = useMemo(
        () => orderedFilterItems.filter((item) => !isPinnedMovieFilterField(item.key)),
        [orderedFilterItems],
    );

    const moveFilterItem = useCallback((key: string, direction: -1 | 1) => {
        if (isPinnedMovieFilterField(key)) return;
        setEditingConfig((prev) => {
            const movable = sortMovieFilterConfigItems(filterConfigItems, prev)
                .filter((item) => !isPinnedMovieFilterField(item.key));
            const currentIndex = movable.findIndex((item) => item.key === key);
            const targetIndex = currentIndex + direction;
            if (currentIndex < 0 || targetIndex < 0 || targetIndex >= movable.length) {
                return prev;
            }
            const reordered = [...movable];
            const [moved] = reordered.splice(currentIndex, 1);
            reordered.splice(targetIndex, 0, moved);
            const updated = {...prev};
            reordered.forEach((item, index) => {
                updated[item.key] = {
                    ...(updated[item.key] ?? {visible: true, order: item.defaultOrder}),
                    order: index,
                };
            });
            PINNED_MOVIE_FILTER_KEYS.forEach((pinnedKey, index) => {
                updated[pinnedKey] = {
                    ...(updated[pinnedKey] ?? {visible: true}),
                    order: reordered.length + index,
                };
            });
            return updated;
        });
    }, []);

    const handleSave = useCallback(() => {
        const normalized = {...editingConfig};
        movableFilterItems.forEach((item, index) => {
            normalized[item.key] = {
                ...(normalized[item.key] ?? {visible: true, order: item.defaultOrder}),
                order: index,
            };
        });
        PINNED_MOVIE_FILTER_KEYS.forEach((pinnedKey, index) => {
            normalized[pinnedKey] = {
                ...(normalized[pinnedKey] ?? {visible: true}),
                order: movableFilterItems.length + index,
            };
        });
        onSave(normalized);
        updateMovieFilterConfig(normalized).catch(() => message.error("保存失败"));
        onClose();
    }, [editingConfig, message, onSave, onClose, movableFilterItems]);

    return (
        <Drawer
            title="筛选条件配置"
            open={open}
            onClose={onClose}
            size={400}
            footer={
                <Button type="primary" block onClick={handleSave}>
                    保存配置
                </Button>
            }
        >
            <List
                dataSource={orderedFilterItems.map((item) => ({
                    ...item,
                    config: editingConfig[item.key] ?? {visible: true, order: item.defaultOrder},
                }))}
                renderItem={({key, label, config: itemConfig}) => {
                    const pinned = isPinnedMovieFilterField(key);
                    const movableIndex = movableFilterItems.findIndex((item) => item.key === key);
                    return (
                    <List.Item>
                        <div
                            className={styles.filterConfigRow}
                            data-testid={`filter-config-item-${key}`}
                            data-filter-key={key}
                        >
                            <Space size={0}>
                                <Button
                                    size="small"
                                    type="text"
                                    aria-label={`上移 ${label}`}
                                    disabled={pinned || movableIndex <= 0}
                                    onClick={() => moveFilterItem(key, -1)}
                                >↑</Button>
                                <Button
                                    size="small"
                                    type="text"
                                    aria-label={`下移 ${label}`}
                                    disabled={pinned || movableIndex < 0 || movableIndex >= movableFilterItems.length - 1}
                                    onClick={() => moveFilterItem(key, 1)}
                                >↓</Button>
                            </Space>
                            <Typography.Text className={styles.filterConfigLabel}>{label}</Typography.Text>
                            <Switch
                                size="small"
                                checked={itemConfig.visible}
                                onChange={(checked) => updateEditingConfig(key, {visible: checked})}
                            />
                            <DefaultValueInput
                                filterKey={key}
                                value={itemConfig.defaultValue}
                                onChange={(val) => updateEditingConfig(key, {defaultValue: val})}
                            />
                        </div>
                    </List.Item>
                    );
                }}
            />
        </Drawer>
    );
}
