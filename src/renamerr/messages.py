"""Plain-English user-facing messages for the Renamerr application."""

MESSAGES = {
    "step_add": "1  Add",
    "step_review": "2  Review",
    "step_apply": "3  Apply",
    "add_title": "Add media folders",
    "drop_hint": "Drop folders here, or choose Add Folder.",
    "type_label": "Type:",
    "add_folder": "Add Folder…",
    "remove_selected": "Remove Selected",
    "scan_folders": "Scan Folders",
    "folder_dialog": "Add media folder",
    "review_select_all": "Select All",
    "review_select_none": "Select None",
    "review_only_green": "Only Green",
    "review_step_by_step": "Step-by-step",
    "review_search_again": "Search again…",
    "review_details_hint": "Select an item to see its match and review notes.",
    "review_no_match": "No confirmed match",
    "apply_title": "Apply changes",
    "apply_empty_summary": "No rename plan is ready.",
    "undo_last_batch": "Undo Last Batch",
    "apply_changes": "Apply Approved Changes",
    "rename_preview_tab": "Rename preview",
    "metadata_checks_tab": "Metadata checks",
    "media_types": ("Auto", "Movies", "TV", "Books", "Audiobooks"),
    "scan_running": "Scanning folders. No files will be changed.",
    "scan_failed": "Folder scan failed. No files were changed.",
    "no_plan_ready": "No rename plan is ready yet. Confirm the matches before applying changes.",
    "scan_summary": "Scanned {count} supported media files. No files changed.",
    "plan_ready": "{count} operations are ready. Review the names and selections before applying.",
    "no_checked_items": "Select at least one green item before applying changes.",
    "confirm_apply": (
        "Apply {count} file and folder changes? Existing files will never be overwritten."
    ),
    "apply_success": "Applied {count} operations. You can undo this batch.",
    "apply_blocked": "Safety checks stopped the batch before any files were changed.",
    "undo_success": "The selected batch was undone.",
    "undo_running": "Undoing the selected batch…",
    "metadata_tab_intro": (
        "Use the Add step to choose folders. Select a video here to check its match; "
        "no files change during review."
    ),
}
