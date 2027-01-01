from html import escape

import streamlit as st
from datetime import date, datetime, timedelta

from utils.task_helpers import TASK_STATUSES
from utils.db_helpers import (
    add_kid,
    update_kid,
    delete_kid,
    add_parent,
    update_parent,
    delete_parent,
    add_tasks,
    delete_task,
    add_books,
    add_task_template,
    update_task_template,
    delete_task_template,
    replace_task_templates,
    add_book_template,
    replace_book_template,
    delete_book_template,
    replace_book_templates,
    add_surah,
    add_surahs,
    update_surah,
    delete_surah,
    reset_all_points,
    reset_monthly_points,
    reset_person_points,
    delete_done_tasks,
    add_points_adjustment,
    delete_points_adjustment,
    add_meeting_template,
    update_meeting_template,
    delete_meeting_template,
    add_meeting_note
)
from utils.storage_helpers import upload_profile_photo, delete_profile_photo
from utils.task_helpers import get_effective_points
from utils.admin_helpers import load_admin_password, save_admin_password
from utils.kiosk_helpers import get_prayer_times, get_audio_bytes, get_weather
from utils.page_chrome import render_admin_section_header, render_focus_panel, render_page_header, render_stat_strip, render_user_select_scope
from utils.styles import avatar_image


def admin_page(data):
    render_page_header("Admin", "Shape the household system: people, routines, content, and settings.", "Control room")
    render_stat_strip([
        ("People", str(len(data.get("kids", [])) + len(data.get("parents", []))), "profiles in the household"),
        ("Tasks", str(len(data.get("tasks", []))), "assigned and scheduled"),
        ("Content", str(len(data.get("books", [])) + len(data.get("surahs", []))), "books and Quran items"),
    ])
    render_focus_panel("Control surface", "One place to tune the home", "Use the section rail below to manage people, routines, content, and kiosk mode", str(len(data.get("tasks", []))), "task records")

    admin_tabs = [
        ("parents", "Parents"),
        ("children", "Children"),
        ("task_list", "Task list"),
        ("assign_task", "Assign task"),
        ("remove_task", "Remove task"),
        ("book_list", "Book list"),
        ("assign_book", "Assign book"),
        ("surah_list", "Quran list"),
        ("assign_surah", "Assign Quran"),
        ("bonus_penalty", "Bonus / penalty"),
        ("meeting_templates", "Meeting templates"),
        ("kiosk", "Kiosk"),
        ("settings", "Settings")
    ]

    if "admin_tab" not in st.session_state:
        st.session_state.admin_tab = "parents"

    tab_labels = [t[1] for t in admin_tabs]
    tab_keys = [t[0] for t in admin_tabs]
    current_index = tab_keys.index(st.session_state.admin_tab)

    selected_label = st.radio(
        "Admin section",
        tab_labels,
        index=current_index,
        key="admin_tab_radio",
        horizontal=True,
    )

    selected_key = tab_keys[tab_labels.index(selected_label)]
    if selected_key != st.session_state.admin_tab:
        st.session_state.admin_tab = selected_key
        st.rerun()

    st.divider()

    active = st.session_state.admin_tab

    if active == "parents":
        parents_tab(data)
    elif active == "children":
        add_child_tab(data)
    elif active == "task_list":
        task_list_tab(data)
    elif active == "assign_task":
        assign_task_tab(data)
    elif active == "remove_task":
        remove_assignment_tab(data)
    elif active == "book_list":
        book_list_tab(data)
    elif active == "assign_book":
        assign_book_tab(data)
    elif active == "surah_list":
        surah_list_tab(data)
    elif active == "assign_surah":
        assign_surah_tab(data)
    elif active == "bonus_penalty":
        bonus_penalty_tab(data)
    elif active == "meeting_templates":
        meeting_templates_tab(data)
    elif active == "kiosk":
        kiosk_settings_tab(data)
    elif active == "settings":
        settings_tab(data)


# -----------------------
# Shared profile UI
# -----------------------

def _make_close_handler(state_key):
    """Return a callable that collapses the editor that owns `state_key`."""
    def _close():
        st.session_state[state_key] = None
    return _close


def _render_profile_row(profile, photo_field, details, edit_key, delete_key, selected=False):
    """Draw one parent or child row. Returns "edit"/"delete" when a button is pressed."""
    with st.container(border=True):
        avatar_col, detail_col, edit_col, delete_col = st.columns([1, 3, 1, 1], gap="medium")

        with avatar_col:
            avatar_image(profile.get(photo_field) or "", width=72)

        with detail_col:
            meta = "".join(f'<div class="entity-meta">{escape(line)}</div>' for line in details if line)
            card_class = "entity-row admin-grid-card user-card is-selected" if selected else "entity-row admin-grid-card user-card"
            st.markdown(
                f'<div class="{card_class}"><div>'
                f'<div class="entity-title">{escape(str(profile.get("name", "")))}</div>'
                f'{meta}</div></div>',
                unsafe_allow_html=True,
            )

        pressed = None
        with edit_col:
            if st.button(
                "✏️ Edit",
                key=edit_key,
                use_container_width=True,
                type="primary" if selected else "secondary",
            ):
                pressed = "edit"
        with delete_col:
            if st.button("🗑️ Delete", key=delete_key, use_container_width=True):
                pressed = "delete"

    return pressed


def _render_profile_fields(fields, key_prefix):
    """Render the editor's text/number inputs and return their values by key."""
    values = {}
    for field in fields:
        key = f"{key_prefix}_{field['key']}"
        if field["kind"] == "number":
            values[field["key"]] = st.number_input(
                field["label"],
                min_value=field.get("min", 1),
                max_value=field.get("max", 18),
                value=field["value"],
                step=1,
                key=key,
            )
        else:
            values[field["key"]] = st.text_input(
                field["label"],
                value=field["value"],
                key=key,
                placeholder=field.get("placeholder", ""),
            )
    return values


# -----------------------
# Parents Management
# -----------------------

def parents_tab(data):
    render_admin_section_header("Parents management", "Profiles, contacts, and household roles.", "01 / PEOPLE")
    st.caption("Add and manage parent profiles for task and book assignments.")

    # Add Parent Form
    st.markdown('<div class="admin-create-panel"><span>ADD A PERSON</span><strong>Add a new parent</strong><small>Give a parent a profile so tasks and books can reach them.</small></div>', unsafe_allow_html=True)
    with st.form("add_parent_form"):
        col1, col2 = st.columns([1, 2])

        with col1:
            uploaded_photo = st.file_uploader(
                "Profile photo",
                type=["jpg", "jpeg", "png"],
                key="new_parent_photo"
            )

        with col2:
            name = st.text_input("Parent name")
            email = st.text_input("Email (optional)")
            phone = st.text_input("Phone (optional)")

        submitted = st.form_submit_button("Add Parent")

        if submitted:
            if not name.strip():
                st.error("Please enter the parent's name.")
                return

            photo_url = None

            if uploaded_photo:
                try:
                    photo_url = upload_profile_photo(
                        uploaded_photo.getvalue(),
                        uploaded_photo.name
                    )
                    st.success("Photo uploaded!")
                except Exception as e:
                    st.error(f"Failed to upload photo: {e}")

            add_parent(
                name=name.strip(),
                email=email.strip() if email else None,
                phone=phone.strip() if phone else None,
                photo_url=photo_url
            )

            st.success("Parent added successfully! ✅")
            st.rerun()

    st.divider()

    # Display Parents
    st.markdown('<div class="admin-inventory-heading"><span>PARENT DIRECTORY</span><strong>Your parents</strong><small>Open a profile to change its photo or contact details.</small></div>', unsafe_allow_html=True)
    parents = data.get("parents", [])

    if not parents:
        st.caption("No parents added yet.")
        return

    for parent in parents:
        details = []
        if parent.get("email"):
            details.append(f"📧 {parent['email']}")
        if parent.get("phone"):
            details.append(f"📞 {parent['phone']}")

        pressed = _render_profile_row(
            parent,
            "photo_url",
            details,
            edit_key=f"edit_parent_{parent['id']}",
            delete_key=f"delete_parent_{parent['id']}",
            selected=st.session_state.get("editing_parent_id") == parent["id"],
        )

        if pressed == "edit":
            st.session_state.editing_parent_id = parent["id"]
            st.rerun()

        if pressed == "delete":
            if parent.get("photo_url"):
                delete_profile_photo(parent["photo_url"])

            delete_parent(parent['id'])
            st.success(f"Parent '{parent['name']}' removed.")
            st.rerun()

        if st.session_state.get("editing_parent_id") == parent["id"]:
            _render_profile_editor(
                profile=parent,
                photo_field="photo_url",
                fields=[
                    {"label": "Parent name", "key": "name", "kind": "text",
                     "value": parent.get("name") or "", "required": True},
                    {"label": "Email", "key": "email", "kind": "text",
                     "value": parent.get("email") or "", "placeholder": "name@example.com"},
                    {"label": "Phone", "key": "phone", "kind": "text",
                     "value": parent.get("phone") or "", "placeholder": "Optional"},
                ],
                form_key=f"edit_parent_form_{parent['id']}",
                save_handler=update_parent,
                close_handler=_make_close_handler("editing_parent_id"),
            )


def _render_profile_editor(profile, photo_field, fields, form_key, save_handler, close_handler):
    """Shared parent/child editor.

    The photo uploader lives inside the form so a single "Save changes" commits
    the picture and the details together. "Remove photo" has to sit outside the
    form: st.button is not allowed inside st.form, and reaching for it there
    raised and took the name, age and save button down with it, which is what
    made the uploader look like it had no submit button at all.
    """
    photo_url = profile.get(photo_field)

    st.markdown(
        f'<div class="admin-create-panel"><span>EDITING PROFILE</span>'
        f'<strong>{escape(str(profile.get("name", "")))}</strong>'
        f'<small>Pick a photo, adjust the details, then save everything in one go.</small></div>',
        unsafe_allow_html=True,
    )

    with st.form(form_key):
        photo_col, field_col = st.columns([1, 2], gap="medium")

        with photo_col:
            uploaded_photo = st.file_uploader(
                "Profile photo",
                type=["jpg", "jpeg", "png"],
                key=f"{form_key}_photo",
            )
            st.caption("JPG or PNG. Saved when you press Save changes.")

        with field_col:
            values = _render_profile_fields(fields, form_key)

        save_col, cancel_col = st.columns([2, 1], gap="medium")
        with save_col:
            save_clicked = st.form_submit_button("Save changes", type="primary")
        with cancel_col:
            cancel_clicked = st.form_submit_button("Cancel")

    if cancel_clicked:
        close_handler()
        st.rerun()

    # Deliberately outside the form, see the note above.
    if photo_url and st.button("🗑️ Remove photo", key=f"{form_key}_remove_photo"):
        delete_profile_photo(photo_url)
        save_handler(profile["id"], {photo_field: None})
        st.success("Photo removed.")
        close_handler()
        st.rerun()

    if not save_clicked:
        return

    updates = {}
    for field in fields:
        raw = values.get(field["key"])
        if field["kind"] == "number":
            updates[field["key"]] = int(raw)
        else:
            text = str(raw).strip()
            if field.get("required"):
                if not text:
                    st.error(f"Please enter a {field['label'].lower()}.")
                    return
                updates[field["key"]] = text
            else:
                updates[field["key"]] = text or None

    if uploaded_photo:
        # Upload first: deleting the old picture before the new one lands would
        # throw the photo away whenever the upload failed.
        try:
            new_photo = upload_profile_photo(uploaded_photo.getvalue(), uploaded_photo.name)
        except Exception as exc:
            st.error(f"Could not upload that photo: {exc}")
            return
        if photo_url:
            delete_profile_photo(photo_url)
        updates[photo_field] = new_photo

    save_handler(profile["id"], updates)
    st.success(f"{profile.get('name', '')} updated.")
    close_handler()
    st.rerun()


# -----------------------
# Add Child
# -----------------------

def add_child_tab(data):
    render_admin_section_header("Children management", "Build the people who will use the board every day.", "02 / PEOPLE")

    # Add Child Form
    st.markdown('<div class="admin-create-panel"><span>ADD A PERSON</span><strong>Add a new child</strong><small>Create the profile the board and daily routines will follow.</small></div>', unsafe_allow_html=True)
    with st.form("add_child_form"):
        col1, col2 = st.columns([1, 2])

        with col1:
            uploaded_photo = st.file_uploader(
                "Profile photo",
                type=["jpg", "jpeg", "png"],
                key="new_kid_photo"
            )

        with col2:
            name = st.text_input("Child name")
            age = st.number_input("Age", min_value=1, max_value=18, value=6)

        submitted = st.form_submit_button("Add Child")

        if submitted:
            if not name.strip():
                st.error("Please enter the child's name.")
                return

            photo_url = None

            if uploaded_photo:
                try:
                    photo_url = upload_profile_photo(
                        uploaded_photo.getvalue(),
                        uploaded_photo.name
                    )
                    st.success("Photo uploaded!")
                except Exception as e:
                    st.error(f"Failed to upload photo: {e}")

            add_kid(
                name=name.strip(),
                age=int(age),
                photo_path=photo_url
            )

            st.success("Child added successfully.")
            st.rerun()

    st.divider()

    # Display Children
    st.markdown('<div class="admin-inventory-heading"><span>CHILD DIRECTORY</span><strong>Your children</strong><small>Open a profile to change the photo, name or age.</small></div>', unsafe_allow_html=True)
    kids = data.get("kids", [])

    if not kids:
        st.caption("No children added yet.")
        return

    for kid in kids:
        details = [f"Age: {kid.get('age', 'Not set')}"]

        pressed = _render_profile_row(
            kid,
            "photo_path",
            details,
            edit_key=f"edit_kid_{kid['id']}",
            delete_key=f"delete_kid_{kid['id']}",
            selected=st.session_state.get("editing_kid_id") == kid["id"],
        )

        if pressed == "edit":
            st.session_state.editing_kid_id = kid["id"]
            st.rerun()

        if pressed == "delete":
            if kid.get("photo_path"):
                delete_profile_photo(kid["photo_path"])

            delete_kid(kid['id'])
            st.success(f"Child '{kid['name']}' removed.")
            st.rerun()

        if st.session_state.get("editing_kid_id") == kid["id"]:
            _render_profile_editor(
                profile=kid,
                photo_field="photo_path",
                fields=[
                    {"label": "Child name", "key": "name", "kind": "text",
                     "value": kid.get("name") or "", "required": True},
                    {"label": "Age", "key": "age", "kind": "number",
                     "value": int(kid.get("age") or 6), "min": 1, "max": 18},
                ],
                form_key=f"edit_kid_form_{kid['id']}",
                save_handler=update_kid,
                close_handler=_make_close_handler("editing_kid_id"),
            )


# -----------------------
# Task List
# -----------------------

def task_list_tab(data):
    render_admin_section_header("Task list", "Shape reusable routines before assigning them.", "03 / ROUTINES")

    templates = sorted(data["task_templates"], key=lambda t: t["title"].lower())
    average_points = round(sum(int(t.get("default_points", 0)) for t in templates) / len(templates)) if templates else 0
    render_stat_strip([
        ("Routines", str(len(templates)), "reusable task templates"),
        ("Average", str(average_points), "default points"),
        ("Assigned", str(len(data.get("tasks", []))), "task records in the home"),
    ])

    # Initialize editing state
    if "editing_task_id" not in st.session_state:
        st.session_state.editing_task_id = None

    if "pending_action" in st.session_state:
        action_type, action_value = st.session_state.pending_action
        if action_type == "task_added":
            st.success(f"✅ Task '{action_value}' is added!")
        elif action_type == "task_removed":
            st.success("✅ Task is removed!")
        del st.session_state.pending_action

    st.markdown('<div class="admin-create-panel"><span>BUILD A ROUTINE</span><strong>Add a new task template</strong><small>Give the household a repeatable action with a clear reward value.</small></div>', unsafe_allow_html=True)

    col1, col2 = st.columns([3, 1])
    with col1:
        title = st.text_input("Task name", placeholder="Enter task name...", label_visibility="collapsed")
    with col2:
        default_points = st.number_input("Points", min_value=1, max_value=100, value=10, label_visibility="collapsed")

    if st.button("Add Task", type="primary"):
        if not title.strip():
            st.error("Please enter a task name.")
        else:
            add_task_template(
                title=title.strip(),
                default_points=int(default_points)
            )
            st.session_state.pending_action = ("task_added", title.strip())
            st.rerun()

    st.divider()

    st.markdown('<div class="admin-inventory-heading"><span>ROUTINE LIBRARY</span><strong>Your tasks</strong><small>Search, tune, or remove reusable routines.</small></div>', unsafe_allow_html=True)

    search_task = st.text_input("🔍 Search tasks", placeholder="Type task name to filter...", label_visibility="collapsed")
    filtered = [t for t in templates if search_task.lower() in t["title"].lower()] if search_task else templates

    if not filtered:
        if search_task:
            st.caption("No tasks match your search.")
        else:
            st.caption("No tasks in the task list yet.")
    else:
        prefix = f"Showing {len(filtered)} of {len(templates)}" if search_task else f"Total {len(templates)}"
        st.caption(f"{prefix} task(s)")

    for start in range(0, len(filtered), 3):
        row = st.columns(3, gap="medium")
        for col, template in zip(row, filtered[start:start + 3]):
            with col:
                render_task_template_card(template)


def render_task_template_card(template):
    with st.container(border=True):
        if st.session_state.editing_task_id != template["id"]:
            st.markdown(
                f'<div class="entity-row admin-grid-card">'
                f'<div class="entity-icon admin-resource-icon">TASK</div>'
                f'<div><div class="entity-title">{template["title"]}</div>'
                f'<div class="entity-meta">{template["default_points"]} points</div></div></div>',
                unsafe_allow_html=True,
            )
            edit_cols = st.columns(2)
            with edit_cols[0]:
                if st.button("Edit", key=f"edit_btn_task_{template['id']}", use_container_width=True):
                    st.session_state.editing_task_id = template["id"]
                    st.rerun()
            with edit_cols[1]:
                if st.button("Delete", key=f"del_btn_task_{template['id']}", use_container_width=True):
                    delete_task_template(template["id"])
                    st.session_state.pending_action = ("task_removed", None)
                    st.rerun()
        else:
            new_title = st.text_input("Task name", value=template["title"], key=f"tt_{template['id']}")
            new_points = st.number_input("Default points", min_value=1, max_value=100, value=int(template.get("default_points", 10)), key=f"tp_{template['id']}")
            edit_cols = st.columns(2)
            with edit_cols[0]:
                if st.button("Save", key=f"save_task_{template['id']}", use_container_width=True):
                    if not new_title.strip():
                        st.error("Task name is required.")
                    else:
                        update_task_template(template["id"], {"title": new_title.strip(), "default_points": int(new_points)})
                        st.session_state.editing_task_id = None
                        st.rerun()
            with edit_cols[1]:
                if st.button("Cancel", key=f"cancel_task_{template['id']}", use_container_width=True):
                    st.session_state.editing_task_id = None
                    st.rerun()


# -----------------------
# Meeting Templates
# -----------------------

def meeting_templates_tab(data):
    render_admin_section_header("Meeting templates", "Keep the family conversation ready to repeat.", "04 / ROUTINES")
    st.caption("Create reusable common agenda items, then add selected ones to the weekly Meeting list.")

    templates = sorted(data.get("meeting_templates", []), key=lambda t: t["title"].lower())

    if "editing_meeting_template_id" not in st.session_state:
        st.session_state.editing_meeting_template_id = None

    # ── Add template ──
    st.write("### Add new template")
    with st.form("add_meeting_template_form"):
        t_col1, t_col2 = st.columns([3, 1])
        with t_col1:
            t_title = st.text_input("Title", placeholder="e.g. Review weekly homework", key="mt_title")
        with t_col2:
            t_author = st.text_input("Author (optional)", placeholder="e.g. Mum", key="mt_author")
        t_content = st.text_area(
            "Details (optional)",
            placeholder="Anything to remember about this item...",
            height=80,
            key="mt_content",
        )
        t_submit = st.form_submit_button("Save Template", type="primary", use_container_width=True)
        if t_submit:
            if not t_title.strip():
                st.error("Please enter a title.")
            else:
                add_meeting_template(
                    title=t_title.strip(),
                    content=t_content.strip() if t_content.strip() else None,
                    author=t_author.strip() if t_author.strip() else None,
                )
                st.success("✅ Template added!")
                st.rerun()

    st.divider()

    # ── Add selected to meeting list ──
    st.write("### Add to meeting list")
    if not templates:
        st.caption("No templates yet. Add one above.")
    else:
        t_options = {t["title"]: t for t in templates}
        selected_titles = st.multiselect("Choose templates to add to the meeting list", list(t_options.keys()))
        if st.button("➕ Add Selected to Meeting", type="primary", disabled=not selected_titles):
            if not selected_titles:
                st.error("Select at least one template.")
            else:
                for title in selected_titles:
                    t = t_options[title]
                    add_meeting_note(
                        title=t["title"],
                        content=(t.get("content") or "").strip() or None,
                        author=(t.get("author") or "").strip() or None,
                    )
                st.success(f"✅ {len(selected_titles)} item(s) added to the Meeting list!")
                st.rerun()

    st.divider()

    # ── Manage templates ──
    st.write("### Your templates")

    search_templ = st.text_input("🔍 Search templates", placeholder="Type title to filter...", key="mt_search", label_visibility="collapsed")
    filtered = [t for t in templates if search_templ.lower() in t["title"].lower()] if search_templ else templates

    if not filtered:
        st.caption("No templates match your search." if search_templ else "No templates yet.")
    else:
        st.caption(f"Total {len(templates)} template(s)")

    for template in filtered:
        template_id = template["id"]
        is_editing = st.session_state.editing_meeting_template_id == template_id
        with st.container(border=True):
            if not is_editing:
                col_info, col_actions = st.columns([4, 1])
                with col_info:
                    st.markdown(f"**📌 {template['title']}**")
                    if template.get("author"):
                        st.caption(f"👤 {template['author']}")
                with col_actions:
                    act_cols = st.columns(2)
                    with act_cols[0]:
                        if st.button("✏️", key=f"edit_btn_mt_{template_id}", help="Edit"):
                            st.session_state.editing_meeting_template_id = template_id
                            st.rerun()
                    with act_cols[1]:
                        if st.button("🗑️", key=f"del_btn_mt_{template_id}", help="Delete"):
                            delete_meeting_template(template_id)
                            st.rerun()
                if template.get("content"):
                    st.markdown(template["content"])
            else:
                st.markdown(f"**Edit: {template['title']}**")
                with st.form(f"edit_meeting_template_form_{template_id}"):
                    et_title = st.text_input("Title", value=template["title"], key=f"emt_{template_id}")
                    et_content = st.text_area("Details", value=template.get("content") or "", height=80, key=f"emc_{template_id}")
                    et_author = st.text_input("Author (optional)", value=template.get("author") or "", key=f"ema_{template_id}")
                    ecol1, ecol2 = st.columns(2)
                    with ecol1:
                        et_save = st.form_submit_button("💾 Save", use_container_width=True)
                    with ecol2:
                        et_cancel = st.form_submit_button("Cancel", use_container_width=True)
                if et_save:
                    if not et_title.strip():
                        st.error("Please enter a title.")
                    else:
                        update_meeting_template(template_id, {
                            "title": et_title.strip(),
                            "content": et_content.strip() if et_content.strip() else None,
                            "author": et_author.strip() if et_author.strip() else None,
                        })
                        st.session_state.editing_meeting_template_id = None
                        st.success("Template updated!")
                        st.rerun()
                if et_cancel:
                    st.session_state.editing_meeting_template_id = None
                    st.rerun()


def clean_task_templates(templates):
    cleaned = []

    for template in templates:
        title = str(template.get("title", "")).strip()

        if not title:
            continue

        default_points = int(template.get("default_points", 10))

        cleaned.append(
            {
                "title": title,
                "default_points": default_points
            }
        )

    return cleaned


# -----------------------
# Assign Task
# -----------------------

def assign_task_tab(data):
    render_admin_section_header("Assign task", "Turn a routine into a dated commitment.", "05 / ROUTINES")

    if not data["kids"] and not data.get("parents"):
        st.info("Add children or parents first.")
        return

    task_templates = sorted(data["task_templates"], key=lambda t: t["title"].lower())

    if not task_templates:
        st.info("Add tasks to the Task List first.")
        return

    task_options = {
        template["title"]: template
        for template in task_templates
    }

    repeat_type = st.radio(
        "Task date option",
        [
            "One date only",
            "Every day",
            "Specific days of the week"
        ],
        horizontal=True
    )

    if repeat_type == "One date only":
        single_date = st.date_input("Due date", value=date.today())
        selected_dates = [single_date]

    elif repeat_type == "Every day":
        dcol1, dcol2 = st.columns(2)
        with dcol1:
            start_date = st.date_input("From date", value=date.today())
        with dcol2:
            end_date = st.date_input("To date", value=date.today() + timedelta(days=7))
        selected_dates = generate_daily_dates(start_date, end_date)

    elif repeat_type == "Specific days of the week":
        dcol1, dcol2 = st.columns(2)
        with dcol1:
            start_date = st.date_input("From date", value=date.today())
        with dcol2:
            end_date = st.date_input("To date", value=date.today() + timedelta(days=30))

        selected_weekdays = st.multiselect(
            "Choose weekdays",
            ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
            default=["Monday", "Wednesday", "Friday"]
        )
        selected_dates = generate_weekday_dates(start_date, end_date, selected_weekdays)

    with st.form("assign_task_form"):
        selected_task_title = st.selectbox(
            "Choose task from list",
            list(task_options.keys())
        )

        selected_assignees = render_assignee_selector(data, "assign_task")

        st.caption(f"📅 {len(selected_dates)} date(s) selected")

        selected_template = task_options[selected_task_title]

        points = st.number_input(
            "Reward points",
            min_value=1,
            max_value=100,
            value=int(selected_template["default_points"])
        )

        status = st.selectbox(
            "Starting column",
            TASK_STATUSES
        )

        submitted = st.form_submit_button("Assign Task")

        if submitted:
            if not selected_dates:
                st.error("Please choose at least one valid date.")
                return

            new_tasks = []

            for due_date in selected_dates:
                for assignee in selected_assignees:
                    new_task = {
                        "title": selected_template["title"],
                        "kid_id": assignee.get("kid_id"),
                        "parent_id": assignee.get("parent_id"),
                        "due_date": due_date.isoformat(),
                        "points": int(points),
                        "status": status,
                        "repeat_type": repeat_type
                    }

                    if status == "Done":
                        year, week, _ = due_date.isocalendar()
                        new_task["completed_date"] = due_date.isoformat()
                        new_task["completed_week"] = f"{year}-W{week}"

                    new_tasks.append(new_task)

            add_tasks(new_tasks)
            st.success(f"✅ Task is added!")
            st.rerun()


# -----------------------
# Remove Assignment
# -----------------------

def remove_assignment_tab(data):
    render_admin_section_header("Remove task assignment", "Clean up assignments without deleting the routine.", "06 / ROUTINES")

    tasks = data.get("tasks", [])
    kids = {k["id"]: k["name"] for k in data.get("kids", [])}
    parents = {p["id"]: p["name"] for p in data.get("parents", [])}

    if not tasks:
        st.caption("No tasks assigned yet.")
        return

    for t in tasks:
        t["_assignee_name"] = None
        if t.get("kid_id"):
            t["_assignee_name"] = kids.get(t["kid_id"])
        elif t.get("parent_id"):
            t["_assignee_name"] = parents.get(t["parent_id"])

    with st.expander("🔍 Filter tasks", expanded=True):
        filter_choices = ["All"]
        if data["kids"]:
            filter_choices.append("All children")
            filter_choices.extend([f"🧒 {k['name']}" for k in data["kids"]])
        if data.get("parents"):
            filter_choices.append("All parents")
            filter_choices.extend([f"👨‍👩‍👧 {p['name']}" for p in data["parents"]])
        with st.container():
            render_user_select_scope()
            selected_filter = st.segmented_control(
                "Filter by", filter_choices, default="All", key="admin_filter_select"
            )

        scol1, scol2 = st.columns(2)
        with scol1:
            search_title = st.text_input("Search by task name", placeholder="Type to filter...")
        with scol2:
            filter_status = st.selectbox(
                "Filter by status",
                ["All", "Backlog", "In Progress", "Done"]
            )

    filtered = tasks
    if search_title:
        filtered = [t for t in filtered if search_title.lower() in t["title"].lower()]
    if selected_filter == "All children":
        filtered = [t for t in filtered if t.get("kid_id")]
    elif selected_filter == "All parents":
        filtered = [t for t in filtered if t.get("parent_id")]
    elif selected_filter.startswith("🧒 "):
        name = selected_filter.replace("🧒 ", "")
        filtered = [t for t in filtered if t.get("kid_id") and t["_assignee_name"] == name]
    elif selected_filter.startswith("👨‍👩‍👧 "):
        name = selected_filter.replace("👨‍👩‍👧 ", "")
        filtered = [t for t in filtered if t.get("parent_id") and t["_assignee_name"] == name]
    if filter_status != "All":
        filtered = [t for t in filtered if t.get("status") == filter_status]

    filtered = list(reversed(filtered))

    if not filtered:
        st.info("No tasks match the current filters.")
        return

    st.caption(f"Showing {len(filtered)} of {len(tasks)} tasks")

    select_all = st.checkbox("Select all", key="select_all_remove")

    selected_ids = set()
    for task in filtered:
        assignee = task["_assignee_name"]
        assignee_display = f"🧒 {assignee}" if task.get("kid_id") else (f"👨‍👩‍👧 {assignee}" if assignee else "Unknown")

        checked = st.checkbox(
            f"📋 **{task['title']}** — {assignee_display} — 📅 {task.get('due_date', 'N/A')} — 📌 {task.get('status', 'N/A')} — ⭐ {task.get('points', 0)} pts",
            key=f"sel_task_{task['id']}",
            value=select_all
        )
        if checked:
            selected_ids.add(task["id"])

    st.divider()

    dcol1, dcol2 = st.columns([1, 5])
    with dcol1:
        if st.button(
            f"🗑️ Delete Selected ({len(selected_ids)})",
            type="primary",
            use_container_width=True,
            disabled=len(selected_ids) == 0
        ):
            for tid in selected_ids:
                delete_task(tid)
            st.success(f"Deleted {len(selected_ids)} task(s)!")
            st.rerun()
    with dcol2:
        st.caption("Tasks are permanently deleted. This cannot be undone.")


def render_assignee_selector(data, key_prefix):
    """Touch-friendly assignee picker with flat name list.
    Returns a list of assignee dicts like [{"kid_id": 1, "parent_id": None}, ...]."""
    choices = []
    if data["kids"]:
        choices.append("All children")
        choices.extend([f"🧒 {k['name']}" for k in data["kids"]])
    if data.get("parents"):
        choices.append("All parents")
        choices.extend([f"👨‍👩‍👧 {p['name']}" for p in data["parents"]])
    if not choices:
        st.warning("No children or parents added yet.")
        return []
    with st.container():
        render_user_select_scope()
        selected = st.radio("Assign to", choices, horizontal=True, key=f"{key_prefix}_name")
    if selected == "All children":
        return [{"kid_id": k["id"], "parent_id": None} for k in data["kids"]]
    if selected == "All parents":
        return [{"kid_id": None, "parent_id": p["id"]} for p in data["parents"]]
    if selected.startswith("🧒 "):
        name = selected.replace("🧒 ", "")
        kid = next(k for k in data["kids"] if k["name"] == name)
        return [{"kid_id": kid["id"], "parent_id": None}]
    if selected.startswith("👨‍👩‍👧 "):
        name = selected.replace("👨‍👩‍👧 ", "")
        parent = next(p for p in data["parents"] if p["name"] == name)
        return [{"kid_id": None, "parent_id": parent["id"]}]
    return []


def render_person_selector(data, key_prefix):
    """Touch-friendly person picker with flat name list.
    Returns (person_id, person_type) or None if nothing selected."""
    choices = [f"🧒 {k['name']}" for k in data["kids"]]
    choices += [f"👨‍👩‍👧 {p['name']}" for p in data.get("parents", [])]
    if not choices:
        st.warning("No children or parents added yet.")
        return None
    with st.container():
        render_user_select_scope()
        selected = st.radio("Select", choices, horizontal=True, key=f"{key_prefix}_name")
    if selected.startswith("🧒 "):
        name = selected.replace("🧒 ", "")
        kid = next(k for k in data["kids"] if k["name"] == name)
        return (kid["id"], "kid")
    name = selected.replace("👨‍👩‍👧 ", "")
    parent = next(p for p in data["parents"] if p["name"] == name)
    return (parent["id"], "parent")


def generate_daily_dates(start_date, end_date):
    if end_date < start_date:
        return []

    dates = []
    current_date = start_date

    while current_date <= end_date:
        dates.append(current_date)
        current_date += timedelta(days=1)

    return dates


def generate_weekday_dates(start_date, end_date, selected_weekdays):
    if end_date < start_date:
        return []

    weekday_numbers = {
        "Monday": 0,
        "Tuesday": 1,
        "Wednesday": 2,
        "Thursday": 3,
        "Friday": 4,
        "Saturday": 5,
        "Sunday": 6
    }

    selected_weekday_numbers = [
        weekday_numbers[day]
        for day in selected_weekdays
    ]

    dates = []
    current_date = start_date

    while current_date <= end_date:
        if current_date.weekday() in selected_weekday_numbers:
            dates.append(current_date)

        current_date += timedelta(days=1)

    return dates


# -----------------------
# Book List
# -----------------------

def book_list_tab(data):
    render_admin_section_header("Book list", "Maintain the shared reading catalogue.", "07 / CONTENT")

    book_templates = sorted(
        data["book_templates"],
        key=lambda book: str(book.get("title", "")).casefold(),
    )
    english = sum(1 for book in book_templates if book.get("language") == "English")
    pages = sum(int(book.get("total_pages", 0)) for book in book_templates)
    render_stat_strip([
        ("Titles", str(len(book_templates)), "in the shared catalogue"),
        ("Pages", str(pages), "available to read"),
        ("English", str(english), f"{len(book_templates) - english} Turkish titles"),
    ])

    if "pending_action" in st.session_state:
        action_type, action_value = st.session_state.pending_action
        if action_type == "book_added":
            st.success(f"✅ Book '{action_value}' is added!")
        elif action_type == "book_removed":
            st.success("✅ Book is removed!")
        del st.session_state.pending_action

    st.markdown('<div class="admin-create-panel"><span>ADD TO THE SHELF</span><strong>Add a new book</strong><small>Create a clean catalogue entry before assigning it to a reader.</small></div>', unsafe_allow_html=True)

    col1, col2 = st.columns([3, 1])
    with col1:
        title = st.text_input("Book name", placeholder="Enter book name...", label_visibility="collapsed")
    with col2:
        total_pages = st.number_input("Pages", min_value=1, max_value=5000, value=100, label_visibility="collapsed")

    col_lang, col_writer = st.columns(2)
    with col_lang:
        language = st.selectbox("Language", ["English", "Turkish"])
    with col_writer:
        writer = st.text_input("Writer (optional)")

    if st.button("Add Book", type="primary"):
        if not title.strip():
            st.error("Please enter the book name.")
        else:
            add_book_template(
                title=title.strip(),
                language=language,
                total_pages=int(total_pages),
                writer=writer.strip() if writer else None
            )
            st.session_state.pending_action = ("book_added", title.strip())
            st.rerun()

    st.divider()

    st.markdown('<div class="admin-inventory-heading"><span>READING CATALOGUE</span><strong>Your books</strong><small>Search, tune, or remove titles from the shared shelf.</small></div>', unsafe_allow_html=True)

    search_book = st.text_input("🔍 Search books", placeholder="Type book name to filter...", label_visibility="collapsed")
    filtered_books = [b for b in book_templates if search_book.lower() in b["title"].lower()] if search_book else book_templates

    if not filtered_books:
        if search_book:
            st.caption("No books match your search.")
        else:
            st.caption("No books in the book list yet.")
    else:
        prefix = f"Showing {len(filtered_books)} of {len(book_templates)}" if search_book else f"Total {len(book_templates)}"
        st.caption(f"{prefix} book(s)")

    for start in range(0, len(filtered_books), 3):
        row = st.columns(3, gap="medium")
        for col, book in zip(row, filtered_books[start:start + 3]):
            with col:
                render_book_template_card(book)


def render_book_template_card(book):
    is_editing = st.session_state.get(f"edit_book_{book['id']}", False)
    with st.container(border=True):
        if not is_editing:
            writer_line = book.get("writer") or "Unknown writer"
            st.markdown(
                f'<div class="entity-row admin-grid-card">'
                f'<div class="entity-icon entity-icon--tall admin-resource-icon">BOOK</div>'
                f'<div><div class="entity-title">{book["title"]}</div>'
                f'<div class="entity-meta">{writer_line} · {book.get("language", "English")} · {book["total_pages"]} pages</div></div></div>',
                unsafe_allow_html=True,
            )
            edit_cols = st.columns(2)
            with edit_cols[0]:
                if st.button("Edit", key=f"edit_btn_book_{book['id']}", use_container_width=True):
                    st.session_state[f"edit_book_{book['id']}"] = True
                    st.rerun()
            with edit_cols[1]:
                if st.button("Delete", key=f"del_btn_book_{book['id']}", use_container_width=True):
                    delete_book_template(book["id"])
                    st.session_state.pending_action = ("book_removed", None)
                    st.rerun()
        else:
            with st.form(f"edit_book_form_{book['id']}"):
                new_title = st.text_input("Book name", value=book["title"], key=f"et_{book['id']}")
                new_writer = st.text_input("Writer", value=book.get("writer", "") or "", key=f"ew_{book['id']}")
                new_lang = st.selectbox("Language", ["English", "Turkish"], index=0 if book.get("language") == "English" else 1, key=f"el_{book['id']}")
                new_pages = st.number_input("Total pages", min_value=1, max_value=5000, value=int(book.get("total_pages", 100)), key=f"ep_{book['id']}")
                edit_cols = st.columns(2)
                with edit_cols[0]: save_clicked = st.form_submit_button("Save", use_container_width=True)
                with edit_cols[1]: cancel_clicked = st.form_submit_button("Cancel", use_container_width=True)
                if save_clicked:
                    if not new_title.strip():
                        st.error("Book name is required.")
                    else:
                        cleaned = clean_book_templates([{"id": book["id"], "title": new_title.strip(), "writer": new_writer.strip() if new_writer.strip() else None, "language": new_lang, "total_pages": int(new_pages)}])
                        if cleaned: replace_book_template(book["id"], cleaned[0])
                        st.session_state[f"edit_book_{book['id']}"] = False
                        st.rerun()
                if cancel_clicked:
                    st.session_state[f"edit_book_{book['id']}"] = False
                    st.rerun()

def clean_book_templates(book_templates):
    cleaned = []

    for book in book_templates:
        title = str(book.get("title", "")).strip()

        if not title:
            continue

        language = book.get("language", "English")

        if language not in ["English", "Turkish"]:
            language = "English"

        total_pages = int(book.get("total_pages", 100))

        writer = str(book.get("writer", "")).strip() if book.get("writer") else None

        cleaned.append(
            {
                "title": title,
                "writer": writer,
                "language": language,
                "total_pages": total_pages
            }
        )

    return cleaned


# -----------------------
# Assign Book
# -----------------------

def assign_book_tab(data):
    render_admin_section_header("Assign book", "Put the next story in the right person’s hands.", "08 / CONTENT")

    if not data["kids"] and not data.get("parents"):
        st.info("Add children or parents first.")
        return

    book_templates = data["book_templates"]

    if not book_templates:
        st.info("Add books to the Book List first.")
        return

    book_options = {
        f"{book['title']} {'— ' + book.get('writer', 'Unknown') if book.get('writer') else ''} ({book['language']}, {book['total_pages']} pages)": book
        for book in book_templates
    }

    with st.form("assign_book_form"):
        selected_book_label = st.selectbox(
            "Choose book from list",
            list(book_options.keys()),
            key="assign_book_select"
        )

        selected_assignees = render_assignee_selector(data, "assign_book")

        selected_book = book_options[selected_book_label]

        if selected_book.get("writer"):
            st.write(f"✍️ **{selected_book['writer']}**")

        st.write(f"Language: **{selected_book['language']}**")
        st.write(f"Total pages: **{selected_book['total_pages']}**")

        submitted = st.form_submit_button("Assign Book")

        if submitted:
            new_books = []

            for assignee in selected_assignees:
                new_book = {
                    "title": selected_book["title"],
                    "kid_id": assignee.get("kid_id"),
                    "parent_id": assignee.get("parent_id"),
                    "language": selected_book["language"],
                    "total_pages": int(selected_book["total_pages"]),
                    "current_page": 0,
                    "status": "In Progress"
                }

                new_books.append(new_book)

            add_books(new_books)
            st.success(f"✅ Book is added!")
            st.rerun()


# -----------------------
# Surah List
# -----------------------

def surah_list_tab(data):
    render_admin_section_header("Quran list", "Maintain the shared Quran and dua catalogue.", "09 / CONTENT")

    library = sorted(
        [
            s for s in data.get("surahs", [])
            if not s.get("kid_id") and not s.get("parent_id")
        ],
        key=lambda s: str(s.get("name", "")).casefold(),
    )
    surah_count = sum(1 for s in library if s.get("type", "surah") == "surah")
    dua_count = len(library) - surah_count
    ayahs = sum(int(s.get("total_ayahs", 0)) for s in library)
    render_stat_strip([
        ("Items", str(len(library)), "in the shared catalogue"),
        ("Ayahs", str(ayahs), "available to memorise"),
        ("Surahs", str(surah_count), f"{dua_count} duas"),
    ])

    if "pending_action" in st.session_state:
        action_type, action_value = st.session_state.pending_action
        if action_type == "surah_added":
            st.success(f"✅ '{action_value}' is added!")
        elif action_type == "surah_removed":
            st.success("✅ Item is removed!")
        del st.session_state.pending_action

    st.markdown('<div class="admin-create-panel"><span>ADD TO THE LIBRARY</span><strong>Add a new surah or dua</strong><small>Create a clean catalogue entry before assigning it to a reader.</small></div>', unsafe_allow_html=True)

    item_type = st.selectbox("Type", ["Surah", "Dua"], key="surah_list_type")

    col1, col2 = st.columns([3, 1])
    with col1:
        title = st.text_input("Name", placeholder="Enter name...", label_visibility="collapsed")
    with col2:
        total_ayahs = st.number_input("Ayahs", min_value=1, max_value=300, value=7, label_visibility="collapsed")

    if st.button("Add to Library", type="primary"):
        if not title.strip():
            st.error("Please enter a name.")
        else:
            add_surah({
                "name": title.strip(),
                "type": item_type.lower(),
                "total_ayahs": int(total_ayahs),
                "memorized_ayahs": 0,
                "status": "In Progress",
                "kid_id": None,
                "parent_id": None
            })
            st.session_state.pending_action = ("surah_added", title.strip())
            st.rerun()

    st.divider()

    st.markdown('<div class="admin-inventory-heading"><span>QURAN CATALOGUE</span><strong>Your surahs and duas</strong><small>Search, tune, or remove items from the shared library.</small></div>', unsafe_allow_html=True)

    search_surah = st.text_input("🔍 Search surahs and duas", placeholder="Type name to filter...", label_visibility="collapsed")
    filtered_surahs = [s for s in library if search_surah.lower() in s["name"].lower()] if search_surah else library

    if not filtered_surahs:
        if search_surah:
            st.caption("No items match your search.")
        else:
            st.caption("No items in the Quran list yet.")
    else:
        prefix = f"Showing {len(filtered_surahs)} of {len(library)}" if search_surah else f"Total {len(library)}"
        st.caption(f"{prefix} item(s)")

    for start in range(0, len(filtered_surahs), 3):
        row = st.columns(3, gap="medium")
        for col, surah in zip(row, filtered_surahs[start:start + 3]):
            with col:
                render_surah_template_card(surah)


def render_surah_template_card(surah):
    is_editing = st.session_state.get(f"edit_surah_{surah['id']}", False)
    with st.container(border=True):
        if not is_editing:
            item_type = surah.get("type", "surah")
            icon = "📖" if item_type == "surah" else "🤲"
            type_label = "Surah" if item_type == "surah" else "Dua"
            st.markdown(
                f'<div class="entity-row admin-grid-card">'
                f'<div class="entity-icon entity-icon--tall admin-resource-icon">{icon}</div>'
                f'<div><div class="entity-title">{surah["name"]}</div>'
                f'<div class="entity-meta">{type_label} · {surah["total_ayahs"]} ayahs</div></div></div>',
                unsafe_allow_html=True,
            )
            edit_cols = st.columns(2)
            with edit_cols[0]:
                if st.button("Edit", key=f"edit_btn_surah_{surah['id']}", use_container_width=True):
                    st.session_state[f"edit_surah_{surah['id']}"] = True
                    st.rerun()
            with edit_cols[1]:
                if st.button("Delete", key=f"del_btn_surah_{surah['id']}", use_container_width=True):
                    delete_surah(surah["id"])
                    st.session_state.pending_action = ("surah_removed", None)
                    st.rerun()
        else:
            with st.form(f"edit_surah_form_{surah['id']}"):
                new_name = st.text_input("Name", value=surah["name"], key=f"esn_{surah['id']}")
                new_type = st.selectbox(
                    "Type",
                    ["Surah", "Dua"],
                    index=0 if surah.get("type", "surah") == "surah" else 1,
                    key=f"est_{surah['id']}",
                )
                new_ayahs = st.number_input(
                    "Total ayahs",
                    min_value=1,
                    max_value=300,
                    value=int(surah.get("total_ayahs", 1)),
                    key=f"esa_{surah['id']}",
                )
                edit_cols = st.columns(2)
                with edit_cols[0]: save_clicked = st.form_submit_button("Save", use_container_width=True)
                with edit_cols[1]: cancel_clicked = st.form_submit_button("Cancel", use_container_width=True)
                if save_clicked:
                    if not new_name.strip():
                        st.error("Name is required.")
                    else:
                        update_surah(surah["id"], {
                            "name": new_name.strip(),
                            "type": new_type.lower(),
                            "total_ayahs": int(new_ayahs),
                        })
                        st.session_state[f"edit_surah_{surah['id']}"] = False
                        st.rerun()
                if cancel_clicked:
                    st.session_state[f"edit_surah_{surah['id']}"] = False
                    st.rerun()


# -----------------------
# Assign Surah
# -----------------------

def assign_surah_tab(data):
    render_admin_section_header("Assign Quran or dua", "Start a focused memorization path.", "10 / CONTENT")

    if not data["kids"] and not data.get("parents"):
        st.info("Add children or parents first.")
        return

    library = sorted(
        [
            s for s in data.get("surahs", [])
            if not s.get("kid_id") and not s.get("parent_id")
        ],
        key=lambda s: str(s.get("name", "")).casefold(),
    )

    if not library:
        st.info("Add surahs or duas to the Quran List first.")
        return

    item_options = {}
    for s in library:
        icon = "📖" if s.get("type", "surah") == "surah" else "🤲"
        type_label = "Surah" if s.get("type", "surah") == "surah" else "Dua"
        label = f"{icon} {s['name']} ({type_label}, {s['total_ayahs']} ayahs)"
        item_options[label] = s

    with st.form("assign_surah_form"):
        selected_label = st.selectbox(
            "Choose surah or dua from list",
            list(item_options.keys()),
            key="assign_surah_item"
        )

        selected_assignees = render_assignee_selector(data, "assign_surah")

        selected = item_options[selected_label]

        type_label = "Surah" if selected.get("type", "surah") == "surah" else "Dua"
        st.write(f"Type: **{type_label}**")
        st.write(f"Total ayahs: **{selected['total_ayahs']}**")

        submitted = st.form_submit_button("Assign Surah/Dua")

        if submitted:
            new_items = []

            for assignee in selected_assignees:
                new_item = {
                    "name": selected["name"],
                    "type": selected.get("type", "surah"),
                    "kid_id": assignee.get("kid_id"),
                    "parent_id": assignee.get("parent_id"),
                    "total_ayahs": int(selected["total_ayahs"]),
                    "memorized_ayahs": 0,
                    "status": "In Progress"
                }
                new_items.append(new_item)

            add_surahs(new_items)
            st.success("✅ Surah/Dua is assigned!")
            st.rerun()


# -----------------------
# Bonus / Penalty
# -----------------------

def bonus_penalty_tab(data):
    render_admin_section_header("Bonus and penalty points", "Make exceptional effort visible and accountable.", "11 / REWARDS")
    st.caption("Add bonus points as a reward or deduct points as a punishment.")

    st.markdown("### ➕ Add Adjustment")

    person = render_person_selector(data, "bonus")
    col1, col2 = st.columns([2, 1])
    with col2:
        points_val = st.number_input("Points", value=10, step=1, key="bonus_points",
                                     help="Positive = bonus, Negative = penalty")

    if st.button("Apply Adjustment", type="primary", use_container_width=True):
        if person is None:
            st.error("Please select a person.")
            return
        person_id, person_type = person
        add_points_adjustment(person_id, person_type, points_val)
        st.success(f"✅ {'Bonus' if points_val > 0 else 'Penalty'} of {points_val} pts applied!")
        st.rerun()

    st.divider()
    st.markdown("### 📜 Adjustment History")

    adjustments = data.get("points_adjustments", [])
    if not adjustments:
        st.info("No adjustments recorded yet.")
        return

    name_lookup = {}
    for kid in data["kids"]:
        name_lookup[("kid", kid["id"])] = f"🧒 {kid['name']}"
    for parent in data.get("parents", []):
        name_lookup[("parent", parent["id"])] = f"👨‍👩‍👧 {parent['name']}"

    sorted_adjustments = sorted(adjustments, key=lambda x: x.get("created_at", ""), reverse=True)

    for adj in sorted_adjustments:
        key = (adj["person_type"], adj["person_id"])
        person_name = name_lookup.get(key, f"Unknown ({adj['person_type']} #{adj['person_id']})")
        pts = adj["points"]
        created = adj.get("created_at", "Unknown")[:10]
        sign = "+" if pts > 0 else ""
        tone = "text-success" if pts > 0 else "text-danger"

        col1, col2, col3, col4 = st.columns([2, 1, 1, 0.7])
        with col1:
            st.write(person_name)
        with col2:
            st.markdown(
                f'<span class="num strong {tone}">{sign}{pts}</span>',
                unsafe_allow_html=True,
            )
        with col3:
            st.write(created)
        with col4:
            if st.button("🗑️", key=f"del_adj_{adj['id']}", help="Delete this adjustment"):
                delete_points_adjustment(adj["id"])
                st.rerun()


# -----------------------
# Kiosk Settings
# -----------------------

def kiosk_settings_tab(data):
    render_admin_section_header("Kiosk control room", "Tune the wall display and verify its browser runtime.", "12 / DISPLAY")
    st.caption("Tune the wall display, preview the screensaver, and verify adhan playback from this browser.")

    from utils.kiosk_helpers import load_kiosk_settings, save_kiosk_settings
    settings = load_kiosk_settings()

    for k, v in settings.items():
        st.session_state.setdefault(f"kiosk_{k}", v)

    prayer_times = get_prayer_times()
    from pathlib import Path as _Path
    _bg_dir = _Path("static/backgrounds")
    _adhan_dir = _Path("static/adhan")
    _bg_count = len([f for f in _bg_dir.iterdir() if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".gif", ".webp")]) if _bg_dir.exists() else 0
    _audio_count = len(list(_adhan_dir.glob("*.mp3"))) if _adhan_dir.exists() else 0
    render_stat_strip([
        ("Backgrounds", str(_bg_count), "screensaver frames"),
        ("Adhan files", f"{_audio_count}/5", "audio library"),
        ("Idle", f"{st.session_state.kiosk_idle_timeout}m", "screensaver delay"),
    ])
    render_focus_panel("Wall runtime", "Kiosk is a browser experience", "Use the direct test controls below; the runtime stays alive while Streamlit reruns.", "LIVE", "browser runtime")

    # ── 1. Toggles ──
    st.write("### Features")
    col1, col2, col3 = st.columns(3)
    with col1:
        st.toggle(
            "Screensaver",
            key="kiosk_screensaver_enabled"
        )
    with col2:
        st.toggle(
            "Adhan",
            key="kiosk_adhan_enabled"
        )
    with col3:
        st.slider(
            "Idle timeout (minutes)",
            min_value=1,
            max_value=30,
            key="kiosk_idle_timeout"
        )

    timeout_val = st.session_state.kiosk_idle_timeout
    st.info(
        f"⏱️ Screensaver will start after **{timeout_val} min** of inactivity. "
        f"Background images loaded: **{_bg_count}**"
    )

    # ── runtime test controls ──
    # These are plain buttons carrying data-kiosk-action, NOT st.button. The
    # persistent runtime listens for them at the parent window and acts in the
    # same tick as the tap, so there is no rerun, no one-shot flag in
    # #kiosk-config, and nothing to poll for. A st.button had to hand the
    # request to the runtime through that flag, which is exactly the kind of
    # hand-off that fails silently on a deployed browser.
    st.markdown(
        '<div class="kiosk-test-row">'
        '<button class="kiosk-test-btn kiosk-test-btn--primary" data-kiosk-action="preview">'
        'Preview screensaver</button>'
        '<button class="kiosk-test-btn" data-kiosk-action="adhan" data-kiosk-prayer="Fajr">'
        'Test adhan</button>'
        '</div>'
        '<div id="kiosk-status" class="kiosk-test-status">'
        '<b data-part="runtime">connecting…</b>'
        '<b data-part="assets">…</b>'
        '<b data-part="state">…</b>'
        '<b data-part="version">…</b>'
        '</div>',
        unsafe_allow_html=True,
    )
    st.caption("The screensaver preview stays up until you tap it. The adhan test plays "
               "immediately; if the browser has blocked sound, tap anywhere once and it "
               "will resume. The controls above do nothing while the line still says "
               "“connecting…” — if it does not change to “Runtime ready”, the "
               "runtime did not start, and the far right will name the reason.")

    # ── 1b. Weather ──
    st.write("### Screensaver weather")
    wcol1, wcol2, wcol3 = st.columns([1, 2, 1])
    with wcol1:
        st.toggle(
            "🌤️ Show weather",
            key="kiosk_weather_enabled"
        )
    with wcol2:
        st.text_input(
            "Weather city",
            key="kiosk_weather_city",
            placeholder="e.g. Cambridge"
        )
    with wcol3:
        st.selectbox(
            "Unit",
            options=["celsius", "fahrenheit"],
            format_func=lambda x: "°C Celsius" if x == "celsius" else "°F Fahrenheit",
            key="kiosk_weather_unit"
        )

    weather_data = get_weather(
        st.session_state.kiosk_weather_city or "Cambridge",
        st.session_state.kiosk_weather_unit
    )
    if weather_data:
        st.success(
            f"🌤️ {weather_data['city']}, {weather_data['country']}: "
            f"{weather_data['icon']} {weather_data['temp']}{weather_data['unit']} – {weather_data['condition']}"
        )
    else:
        st.warning("⚠️ Could not fetch weather. Check the city name and internet connection.")

    save_kiosk_settings(
        screensaver_enabled=st.session_state.kiosk_screensaver_enabled,
        adhan_enabled=st.session_state.kiosk_adhan_enabled,
        idle_timeout=st.session_state.kiosk_idle_timeout,
        weather_enabled=st.session_state.kiosk_weather_enabled,
        weather_city=st.session_state.kiosk_weather_city,
        weather_unit=st.session_state.kiosk_weather_unit,
    )

    st.divider()

    # ── 2. Status Indicators ──
    st.write("### Runtime status")

    st.markdown(
        '<div class="info-box" style="border-left:3px solid var(--accent);">'
        '<strong>Why is nothing happening on the tablet?</strong> The runtime lives in the '
        'browser, so a silent adhan has no server-side trace. Turn on the live readout '
        'below: it paints the real runtime state onto the page, updated every 4 seconds, '
        'so you can see exactly which stage is stuck.</div>',
        unsafe_allow_html=True,
    )

    diag_cols = st.columns([1, 3])
    with diag_cols[0]:
        if st.button("🩺 Show live diagnostics", key="kiosk_diag_toggle",
                     type="primary" if st.session_state.get("kiosk_diagnostics") else "secondary"):
            st.session_state.kiosk_diagnostics = not st.session_state.get(
                "kiosk_diagnostics", False)
            st.rerun()
    with diag_cols[1]:
        if st.session_state.get("kiosk_diagnostics"):
            st.markdown(
                '<span class="kiosk-status active">📺 Live readout is on — top-left of the '
                'screen. Turn it off with the same button.</span>', unsafe_allow_html=True)
        else:
            st.caption("Off. On a wall tablet the amber banner at the bottom means the "
                       "browser is blocking sound until you tap the screen once.")

    from pathlib import Path
    adhan_dir = Path("static/adhan")
    bg_dir = Path("static/backgrounds")
    audio_files = list(adhan_dir.glob("*.mp3")) + list(adhan_dir.glob("*.wav")) + list(adhan_dir.glob("*.m4a"))
    bg_files = [f for f in bg_dir.iterdir() if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".gif", ".webp")] if bg_dir.exists() else []

    status_cols = st.columns(4)
    with status_cols[0]:
        wake_support = st.checkbox("Screen Wake Lock", value=True, disabled=True)
        wake_status = "✅ Supported" if ('wakeLock' in str(st.markdown.__module__) or True) else "⚠️ Not supported"
        if wake_support:
            st.markdown('<span class="kiosk-status active">✅ Wake Lock Active</span>', unsafe_allow_html=True)
        else:
            st.markdown('<span class="kiosk-status warning">⚠️ Not Supported</span>', unsafe_allow_html=True)
        st.caption("Keeps screen on. For older iOS, use Guided Access.")

    with status_cols[1]:
        st.markdown(
            f'<span class="kiosk-status {"active" if len(audio_files) >= 5 else "warning"}">'
            f'{"✅" if len(audio_files) >= 5 else "⚠️"} {len(audio_files)}/5 Adhan files</span>',
            unsafe_allow_html=True
        )
        st.caption("Need: fajr, dhuhr, asr, maghrib, isha")

    with status_cols[2]:
        st.markdown(
            f'<span class="kiosk-status {"active" if len(bg_files) > 0 else "warning"}">'
            f'{"✅" if len(bg_files) > 0 else "⚠️"} {len(bg_files)} background images</span>',
            unsafe_allow_html=True
        )
        st.caption("Place .jpg/.png in static/backgrounds/")

    with status_cols[3]:
        if prayer_times:
            st.markdown('<span class="kiosk-status active">✅ Prayer Times Loaded</span>', unsafe_allow_html=True)
        else:
            st.markdown('<span class="kiosk-status inactive">❌ API Error</span>', unsafe_allow_html=True)
        st.caption("Fetched from Aladhan API (Cambridge)")

    st.divider()

    # ── 3. Today's Prayer Times ──
    st.write("### Today's prayer times")
    if prayer_times:
        cols = st.columns(6)
        prayer_order = ["Fajr", "Sunrise", "Dhuhr", "Asr", "Maghrib", "Isha"]
        icons = ["🌅", "☀️", "🌤️", "🌇", "🌆", "🌃"]
        for i, p in enumerate(prayer_order):
            with cols[i]:
                st.metric(label=f"{icons[i]} {p}", value=prayer_times.get(p, "—"))
        st.caption(f"📅 {prayer_times.get('date', '')}  |  🕌 {prayer_times.get('hijri_date', '')}")
    else:
        st.error("Could not fetch prayer times. Check your internet connection.")

    st.divider()

    # ── 4. Adhan files ──
    # Deliberately NOT a second set of test controls. There used to be a
    # "Test adhan playback" player block here, and it was the one people
    # actually clicked: it sits far below the Kiosk runtime buttons, it only
    # ever played a file through Streamlit's own <audio> element, and the
    # browser's heading anchor (#test-adhan-playback) made it look like a
    # separate page. Two sets of adhan controls read as "one of them is
    # broken". These players are kept only as a file check.
    st.write("### Adhan files")
    st.caption(
        "File check only — these are Streamlit audio players, not the kiosk runtime. "
        "To test the real scheduled adhan and the screensaver, use the buttons at the top "
        "of this section."
    )
    from utils.kiosk_helpers import PRAYER_KEYS
    prayer_names = {"fajr": "Fajr", "dhuhr": "Dhuhr", "asr": "Asr", "maghrib": "Maghrib", "isha": "Isha"}
    test_cols = st.columns(5)
    for i, key in enumerate(PRAYER_KEYS):
        with test_cols[i]:
            st.write(f"**{prayer_names[key]}**")
            audio_bytes = get_audio_bytes(key)
            if audio_bytes:
                st.audio(audio_bytes, format="audio/mp3")
            else:
                st.caption("No file")

    st.divider()

    # ── 5. Quickstart Guide ──
    with st.expander("📖 Quick Setup Guide", expanded=False):
        st.markdown("""
        **To enable all kiosk features, you need to place files in the project folder:**

        1. **Adhan MP3s** → Place in `static/adhan/`:
           - `fajr.mp3`, `dhuhr.mp3`, `asr.mp3`, `maghrib.mp3`, `isha.mp3`
           - Also accepts `.wav`, `.m4a`, `.ogg`

        2. **Background images** → Place in `static/backgrounds/`:
           - Any `.jpg`, `.jpeg`, `.png`, `.gif`, `.webp` files
           - They will rotate every 10 seconds during idle

        3. **iPad setup**:
           - Open the app in Safari → tap Share → "Add to Home Screen"
           - Enable **Guided Access** in iPad Settings for true kiosk mode
           - The app will keep the screen on automatically
        """)


# -----------------------
# Settings
# -----------------------

def settings_tab(data):
    render_admin_section_header("Settings", "Manage the household defaults and app behavior.", "13 / SYSTEM")

    st.info(
        "Main family data is now saved in Supabase. "
        "Profile photos are stored in Supabase Storage."
    )

    st.success("✅ Parent and child profiles with photos are fully available!")

    st.divider()
    render_admin_section_header("Reset points", "Clear accumulated points without changing assignments.", "SYSTEM / RESET")

    st.warning("⚠️ This action cannot be undone. Choose carefully.")

    reset_option = st.radio(
        "What would you like to reset?",
        [
            "Reset ALL points to 0",
            "Delete all Done tasks (permanent)",
            "Reset this month's points to 0",
            "Reset a specific person's points to 0"
        ],
        key="reset_option"
    )

    target_person_id = None
    is_kid = True

    if reset_option == "Reset this month's points to 0":
        from datetime import date
        today = date.today()
        st.info(f"This will reset points for {today.strftime('%B %Y')}")

    elif reset_option == "Reset a specific person's points to 0":
        person = render_person_selector(data, "reset")
        if person is not None:
            target_person_id, person_type = person
            is_kid = person_type == "kid"

    confirm_text = st.text_input(
        "Type RESET to confirm",
        type="default",
        placeholder="Type RESET here...",
        key="reset_confirm"
    )

    if st.button("🚨 Execute Reset", type="primary", use_container_width=True):
        if confirm_text != "RESET":
            st.error("Please type RESET to confirm.")
            return

        from datetime import date

        if reset_option == "Reset ALL points to 0":
            count = reset_all_points()
            st.success(f"✅ All Done task points reset to 0! ({len(count)} tasks affected)")

        elif reset_option == "Delete all Done tasks (permanent)":
            count = delete_done_tasks()
            st.success(f"✅ All Done tasks deleted! ({len(count)} tasks removed)")

        elif reset_option == "Reset this month's points to 0":
            today = date.today()
            count = reset_monthly_points(today.year, today.month)
            st.success(f"✅ Points reset for {today.strftime('%B %Y')}! ({len(count)} tasks affected)")

        elif reset_option == "Reset a specific person's points to 0" and target_person_id is not None:
            count = reset_person_points(target_person_id, is_kid)
            st.success(f"✅ Points reset for selected person! ({len(count)} tasks affected)")

        st.rerun()

    st.divider()
    render_admin_section_header("Change admin password", "Protect this control room across every device.", "SYSTEM / ACCESS")

    with st.form("change_admin_password_form"):
        current_pwd = st.text_input("Current admin password", type="password")
        new_pwd = st.text_input("New admin password", type="password")
        confirm_pwd = st.text_input("Confirm new admin password", type="password")

        if st.form_submit_button("Change Password", type="primary", use_container_width=True):
            if current_pwd != load_admin_password():
                st.error("Current password is incorrect.")
            elif len(new_pwd) < 4:
                st.error("New password must be at least 4 characters.")
            elif new_pwd != confirm_pwd:
                st.error("New password and confirmation do not match.")
            else:
                save_admin_password(new_pwd)
                st.success("✅ Admin password updated successfully!")
