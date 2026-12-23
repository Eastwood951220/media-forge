import {useState, useCallback, useEffect, useMemo} from "react";
import {App, Drawer, List, Switch, Button, Typography, Input, InputNumber, Select, DatePicker} from "antd";
import {HolderOutlined, LockOutlined} from "@ant-design/icons";
import {DndContext, KeyboardSensor, PointerSensor, closestCenter, useSensor, useSensors} from "@dnd-kit/core";
import type {DragEndEvent} from "@dnd-kit/core";
import {SortableContext, arrayMove, sortableKeyboardCoordinates, useSortable, verticalListSortingStrategy} from "@dnd-kit/sortable";
import {CSS} from "@dnd-kit/utilities";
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

interface SortableFilterRowProps {
    filterKey: string;
    label: string;
    config: FilterItemConfig;
    onChange: (key: string, partial: Partial<FilterItemConfig>) => void;
}

function SortableFilterRow({filterKey, label, config, onChange}: SortableFilterRowProps) {
    const pinned = isPinnedMovieFilterField(filterKey);
    const {attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging} = useSortable({
        id: filterKey,
        disabled: {draggable: pinned, droppable: pinned},
    });

    return (
        <List.Item
            ref={setNodeRef}
            className={isDragging ? styles.filterConfigDragging : undefined}
            style={{transform: CSS.Translate.toString(transform && {...transform, x: 0}), transition}}
            data-testid={`filter-config-item-${filterKey}`}
            data-filter-key={filterKey}
        >
            <div className={styles.filterConfigRow}>
                {pinned ? (
                    <span className={styles.filterConfigPinnedHandle} title="固定在末尾" aria-label="固定在末尾">
                        <LockOutlined />
                    </span>
                ) : (
                    <Button
                        ref={setActivatorNodeRef}
                        size="small"
                        type="text"
                        className={styles.filterConfigDragHandle}
                        icon={<HolderOutlined />}
                        {...attributes}
                        {...listeners}
                        aria-label={`拖动 ${label}`}
                        title={`拖动 ${label} 调整顺序`}
                    />
                )}
                <Typography.Text className={styles.filterConfigLabel}>{label}</Typography.Text>
                <Switch
                    size="small"
                    checked={config.visible}
                    onChange={(checked) => onChange(filterKey, {visible: checked})}
                />
                <DefaultValueInput
                    filterKey={filterKey}
                    value={config.defaultValue}
                    onChange={(value) => onChange(filterKey, {defaultValue: value})}
                />
            </div>
        </List.Item>
    );
}

export default function FilterConfigDrawer({open, onClose, config, onSave}: FilterConfigDrawerProps) {
    const {message} = App.useApp();
    const [editingConfig, setEditingConfig] = useState<Record<string, FilterItemConfig>>({});
    const sensors = useSensors(
        useSensor(PointerSensor, {activationConstraint: {distance: 5}}),
        useSensor(KeyboardSensor, {coordinateGetter: sortableKeyboardCoordinates}),
    );

    useEffect(() => {
        if (open) {
            // eslint-disable-next-line react-hooks/set-state-in-effect -- Sync drawer editing state when opening with latest config.
            setEditingConfig({...config});
        }
    }, [open, config]);

    const updateEditingConfig = useCallback((key: string, partial: Partial<FilterItemConfig>) => {
        setEditingConfig((prev) => ({
            ...prev,
            [key]: {...(prev[key] ?? {visible: true, order: filterConfigItems.find((item) => item.key === key)?.defaultOrder ?? 0}), ...partial},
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

    const handleDragEnd = useCallback(({active, over}: DragEndEvent) => {
        if (!over || active.id === over.id ||
            isPinnedMovieFilterField(String(active.id)) || isPinnedMovieFilterField(String(over.id))) return;
        setEditingConfig((prev) => {
            const movable = sortMovieFilterConfigItems(filterConfigItems, prev)
                .filter((item) => !isPinnedMovieFilterField(item.key));
            const currentIndex = movable.findIndex((item) => item.key === active.id);
            const targetIndex = movable.findIndex((item) => item.key === over.id);
            if (currentIndex < 0 || targetIndex < 0) return prev;

            const reordered = arrayMove(movable, currentIndex, targetIndex);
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
            <DndContext
                sensors={sensors}
                collisionDetection={closestCenter}
                onDragEnd={handleDragEnd}
                accessibility={{
                    screenReaderInstructions: {
                        draggable: "按空格开始拖动，方向键调整位置，再按空格放下，按 Escape 取消。",
                    },
                }}
            >
                <SortableContext items={movableFilterItems.map((item) => item.key)} strategy={verticalListSortingStrategy}>
                    <List
                        rowKey="key"
                        dataSource={orderedFilterItems}
                        renderItem={({key, label, defaultOrder}) => (
                            <SortableFilterRow
                                filterKey={key}
                                label={label}
                                config={editingConfig[key] ?? {visible: true, order: defaultOrder}}
                                onChange={updateEditingConfig}
                            />
                        )}
                    />
                </SortableContext>
            </DndContext>
        </Drawer>
    );
}
