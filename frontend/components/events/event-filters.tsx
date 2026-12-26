"use client";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Filter, Search, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  filterFormSchema,
  localDateInput,
  type FilterForm,
} from "@/lib/filters";
import type { EventFilters } from "@/types/events";
export function EventFilterForm({
  filters,
  onChange,
}: {
  filters: EventFilters;
  onChange: (f: EventFilters) => void;
}) {
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<FilterForm>({
    resolver: zodResolver(filterFormSchema),
    defaultValues: {
      event_type: filters.event_type || "",
      created_after: localDateInput(filters.created_after),
      created_before: localDateInput(filters.created_before),
    },
  });
  function submit(v: FilterForm) {
    onChange({
      ...filters,
      offset: 0,
      event_type: v.event_type.trim() || undefined,
      created_after: v.created_after
        ? new Date(v.created_after).toISOString()
        : undefined,
      created_before: v.created_before
        ? new Date(v.created_before).toISOString()
        : undefined,
    });
  }
  return (
    <form onSubmit={handleSubmit(submit)} className="filters">
      <div className="filter-intro">
        <Filter size={15} />
        <span>Filter events</span>
        <span className="ml-auto text-xs font-normal">
          Times use your local timezone
        </span>
      </div>
      <div className="filter-fields">
        <div className="filter-field type-field">
          <label htmlFor="event-type">Event type</label>
          <div className="input-icon">
            <Search size={16} />
            <input
              id="event-type"
              placeholder="e.g. order.created"
              maxLength={100}
              {...register("event_type")}
              aria-invalid={!!errors.event_type}
              aria-describedby={errors.event_type ? "type-error" : undefined}
            />
          </div>
          {errors.event_type && (
            <p id="type-error" role="alert" className="field-error">
              {errors.event_type.message}
            </p>
          )}
        </div>
        <div className="filter-field">
          <label htmlFor="created-after">
            From <span>(inclusive)</span>
          </label>
          <input
            id="created-after"
            type="datetime-local"
            {...register("created_after")}
            aria-invalid={!!errors.created_after}
            aria-describedby={errors.created_after ? "after-error" : undefined}
          />
          {errors.created_after && (
            <p id="after-error" role="alert" className="field-error">
              {errors.created_after.message}
            </p>
          )}
        </div>
        <div className="filter-field">
          <label htmlFor="created-before">
            Until <span>(exclusive)</span>
          </label>
          <input
            id="created-before"
            type="datetime-local"
            {...register("created_before")}
            aria-invalid={!!errors.created_before}
            aria-describedby={
              errors.created_before ? "before-error" : undefined
            }
          />
          {errors.created_before && (
            <p id="before-error" role="alert" className="field-error">
              {errors.created_before.message}
            </p>
          )}
        </div>
        <Button type="submit">Apply filters</Button>
        <Button
          type="button"
          variant="ghost"
          size="icon"
          aria-label="Clear filters"
          onClick={() => onChange({ limit: filters.limit, offset: 0 })}
        >
          <X />
        </Button>
      </div>
    </form>
  );
}
